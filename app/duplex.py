"""Versioned hands-free orchestration. Audio/STT stay live around one agent worker."""
import asyncio
import json
from contextlib import suppress
from time import perf_counter as monotonic
from uuid import uuid4
from anyio import CancelScope

from pydantic import ValidationError
from starlette.websockets import WebSocketDisconnect
from app.web_protocol import (DUPLEX_CONTROL,DuplexStart,DuplexInbound,SpeechStart,SpeechEnd,
    AudioFrame,Interrupt,Delivery,Mute,DuplexEnd,Snapshot,RetrySTT)
from app.turn_execution import TurnExecution,TurnCancelled
from app.voice import VoiceConversation,spoken_reply
from app.sarvam_realtime import SarvamRealtime,RealtimeError
from app.speech_stream import SpeechStream


class DuplexSession:
    def __init__(self,ws,runtime):
        self.ws,self.runtime=ws,runtime
        self.controller,self.voice=runtime.controller,runtime.voice
        self.service=VoiceConversation(self.controller,self.voice)
        self.options=runtime.settings.duplex
        self.token=None; self.epoch=0; self.connected=True; self.ending=False
        self.active=None; self.response_id=None; self.expected=None
        self.frames=asyncio.Queue(maxsize=100)
        self.turns=asyncio.Queue(maxsize=self.options.turn_queue)
        self.outgoing=asyncio.PriorityQueue(maxsize=128); self.seq=0
        self.audio_enabled=False; self.stt_task=None; self.agent_task=None
        self.utterances={}; self.current_utterance=None; self.index=0; self.frame_seq=-1
        self.published={}; self.executions={}; self.next_final=0
        self.recovered_receipts=set()
        self.unanswered=None
        self.stt=None; self.stt_submitted=0; self.stt_billed=None
        self.initial_usage=self.voice.usage() if callable(getattr(self.voice,'usage',None)) else {}

    def speech_usage(self):
        usage=self.voice.usage() if callable(getattr(self.voice,'usage',None)) else {}
        delta={key:round(max(0,value-self.initial_usage.get(key,0)),3) for key,value in usage.items()}
        delta.update(submitted_realtime_stt_seconds=round(self.stt_submitted+(self.stt.sent_seconds if self.stt else 0),3),
            billed_realtime_stt_seconds=round(self.stt_billed,3) if self.stt_billed is not None else None)
        return delta

    async def send(self,payload,audio=None):
        if not self.connected: return
        if audio is not None: raise ValueError('Duplex audio uses existing cancellable HTTP streams')
        self.seq+=1
        priority=2 if payload['type']=='transcript_partial' else 0 if payload['type'] in {'response_cancelled','degraded','ended','error'} else 1
        event={**payload,'v':1,'event_seq':self.seq}
        if priority==2 and self.outgoing.full(): return  # Provisional captions only.
        await asyncio.wait_for(self.outgoing.put((priority,self.seq,event)),5)

    async def writer(self):
        while True:
            _,_,event=await self.outgoing.get()
            try:
                if event['type']=='response' and not self.publishable(event):
                    await self.suppress(event['response'],event.get('transcript'),event.get('timings'))
                    continue
                await self.ws.send_json(event)
            finally: self.outgoing.task_done()

    def publishable(self,event):
        execution=self.executions.get(event.get('response_id'))
        return (not self.ending and event.get('generation')==self.epoch and
                not (execution and execution.cancelled.is_set()))

    async def recover_undelivered(self,response):
        if self.controller.delivery.get(response.get('response_id')).get('presented_at'): return
        receipts=[r for r in response.get('mutation_receipts',[]) if r['mutation_id'] not in self.recovered_receipts]
        if receipts:
            await asyncio.to_thread(self.controller.engine.record_mutation_status,
                                   self.token,'mutation_ack_recovered',receipts)
            self.recovered_receipts.update(r['mutation_id'] for r in receipts)

    async def suppress(self,response,transcript=None,timings=None):
        await self.recover_undelivered(response)
        for request in response.get('dialogue',{}).get('requests',[]):
            if request.get('status')!='locally_blocked': request['superseded']=True
        await self.send({'type':'turn_cancelled','utterance_id':(transcript or {}).get('utterance_id'),
            'generation':self.epoch,'response':{**response,'reply':'','cancelled':True,'code':'TURN_SUPERSEDED'},
            'timings':timings or {},'speech_usage':self.speech_usage()})

    async def error(self,code,message):
        await self.send({'type':'error','code':code,'message':message,'speech_usage':self.speech_usage()})

    async def snapshot(self,**extra):
        generation=self.epoch
        response=await asyncio.to_thread(self.controller.snapshot,self.token)
        if generation==self.epoch:
            await self.send({'type':'snapshot','generation':generation,'response':response,**extra})

    async def publish(self,response,transcript=None,timings=None,*,execution=None):
        generation=response.get('generation',execution.generation if execution else self.epoch)
        if self.ending or generation!=self.epoch or (execution and (execution.cancelled.is_set() or execution.generation!=generation)):
            await self.suppress(response,transcript,timings)
            return False
        response_id=response.get('response_id') or uuid4().hex
        if not response.get('response_id'): self.controller.delivery.generated(response_id,generation)
        response={**response,'response_id':response_id,'generation':generation}
        if execution: self.executions[response_id]=execution
        self.response_id=response_id
        self.published[response_id]=response
        while len(self.published)>40:
            oldest=next(iter(self.published)); self.published.pop(oldest); self.executions.pop(oldest,None)
        stream=None
        if self.runtime.settings.tts_enabled and getattr(self.voice,'streaming',False):
            self.runtime.clear_streams()
            response={**response,'spoken_reply':spoken_reply(response),'modality':'voice'}
            stream=SpeechStream(self,response_id,response,generation)
            self.runtime.streams[response_id]=stream
        else:
            response={**response,'spoken_reply':None,'tts_disabled':True,'modality':'text'}
        await self.send({'type':'response','response_id':response_id,'generation':generation,'response':response,
            'audio_url':'/api/audio/'+response_id if stream else None,'transcript':transcript,'timings':timings or {},'speech_usage':self.speech_usage()})
        return True

    async def interrupt(self,reason='speech'):
        old_id=self.response_id
        # Cancel admission first, without waiting for the controller's inference lock.
        # An admitted transaction settles; no later transaction can start.
        if self.active: await asyncio.to_thread(self.active.cancel)
        self.epoch+=1
        self.runtime.clear_streams()
        if old_id: self.controller.delivery.update(old_id,interrupted=True)
        await self.send({'type':'response_cancelled','response_id':old_id,'generation':self.epoch,'reason':reason})
        # Never invalidate an already acknowledged displayed review.
        if self.token and self.controller.engine.session_state(self.token)['state']=='SUMMARY_PLAYING':
            await asyncio.to_thread(self.controller.engine.cancel_playback,self.token,reason='stopped')

    def continue_speech(self,utterance):
        previous=self.unanswered
        # Mic pre-roll can backdate a following segment by up to 300 ms.
        if not previous or not -.3<=utterance['started_at']-previous['ended_at']<=3:
            return utterance
        combined=previous['text']+'\n'+utterance['text']
        if len(combined)>1000: return utterance
        return {**utterance,'text':combined,'started_at':previous['started_at'],
                'continuation':{'latest_text':utterance['text'],'prior_receipts':previous['receipts']}}

    def remember_unanswered(self,utterance,response=None):
        receipts={r['mutation_id']:r for r in utterance.get('continuation',{}).get('prior_receipts',[])}
        receipts.update({r['mutation_id']:r for r in (response or {}).get('mutation_receipts',[])})
        self.unanswered={**utterance,'receipts':list(receipts.values())}

    async def agent_worker(self):
        while not self.ending:
            utterance=self.continue_speech(await self.turns.get())
            for response_id,response in list(self.published.items()):
                if response.get('mutation_receipts') and not self.controller.delivery.get(response_id).get('presented_at'):
                    await self.recover_undelivered(response)
            started=monotonic()
            execution=TurnExecution(utterance['id'],self.epoch,utterance['started_at'])
            execution.speech_continuation=utterance.get('continuation')
            loop=asyncio.get_running_loop()
            execution.on_phase=lambda status:asyncio.run_coroutine_threadsafe(self.send({'type':'agent_status','status':status,'generation':execution.generation}),loop)
            self.active=execution
            try:
                await self.send({'type':'agent_status','status':'thinking','utterance_id':utterance['id']})
                response=await asyncio.to_thread(self.controller.turn,self.token,utterance['text'],execution=execution,
                    input_id=utterance['id'],detected_language=utterance.get('language'),language_probability=utterance.get('probability'))
                if execution.cancelled.is_set() or response.get('cancelled') or self.ending:
                    self.remember_unanswered(utterance,response)
                    await self.send({'type':'turn_cancelled','utterance_id':utterance['id'],
                        'response':response,'generation':self.epoch,'timings':execution.cancellation_timings(),'speech_usage':self.speech_usage()})
                    await self.snapshot()
                else:
                    published=await self.publish(response,{'text':utterance['text'],'utterance_id':utterance['id'],'critical_uncertain':False,'language':utterance.get('language')},
                        {'controller_seconds':monotonic()-started,'end_of_speech_to_response_seconds':monotonic()-utterance['ended_at'],
                         'endpointing_seconds':utterance.get('endpointing_seconds'),
                         'stt_finalization_seconds':max(0,utterance.get('finalized_at',started)-utterance['ended_at']),
                         'queue_wait_seconds':max(0,started-utterance.get('queued_at',started))},execution=execution)
                    if published: self.unanswered=None
                    else: self.remember_unanswered(utterance,response)
            except TurnCancelled:
                self.remember_unanswered(utterance)
                if not self.ending: await self.snapshot(cancelled_utterance_id=utterance['id'])
            except Exception:
                if not self.ending:
                    await self.error('TURN_UNAVAILABLE','The response could not complete. Check the current draft; no request was automatically replayed.')
                    await self.snapshot()
            finally:
                self.active=None; self.turns.task_done()
                if not self.ending: await self.send({'type':'agent_status','status':'idle','queued':self.turns.qsize(),
                    'utterance_id':utterance['id'],'timings':execution.cancellation_timings()})

    async def stt_loop(self):
        factory=getattr(self.runtime,'realtime_factory',None) or SarvamRealtime
        language=self.controller._settings(self.token)['language']
        adapter=factory(self.runtime.settings.sarvam,language,self.service.keyterms(self.token,language))
        self.stt=adapter
        try:
            async with adapter.open():
                async def sender():
                    while True:
                        try: event,pcm=await asyncio.wait_for(self.frames.get(),20)
                        except asyncio.TimeoutError:
                            await adapter.send('ping'); continue
                        try: await adapter.send(event,pcm)
                        finally: self.frames.task_done()
                async def receiver():
                    async for event in adapter.events(): await self.transcript(event)
                    raise RuntimeError('STT connection ended')
                async def watchdog():
                    while True:
                        await asyncio.sleep(1)
                        if any(item.get('ended_at') and not item.get('accepted') and not item.get('invalid') and monotonic()-item['ended_at']>15 for item in self.utterances.values()):
                            raise RuntimeError('STT finalization timeout')
                send_task=asyncio.create_task(sender()); receive_task=asyncio.create_task(receiver()); watch_task=asyncio.create_task(watchdog())
                self.audio_enabled=True
                await self.send({'type':'microphone','status':'ready'})
                try:
                    done,_=await asyncio.wait({send_task,receive_task,watch_task},return_when=asyncio.FIRST_COMPLETED)
                    for task in done: task.result()
                finally:
                    for task in (send_task,receive_task,watch_task): task.cancel()
                    await asyncio.gather(send_task,receive_task,watch_task,return_exceptions=True)
                    async def drain_meter():
                        await adapter.send('end')
                        async for _ in adapter.events(): pass
                    with suppress(Exception): await asyncio.wait_for(drain_meter(),.5)
        except asyncio.CancelledError: raise
        except Exception as exc:
            self.audio_enabled=False
            for item in self.utterances.values():
                if not item.get('accepted'): item['invalid']=True
            await self.send({'type':'degraded','code':str(exc) if isinstance(exc,RealtimeError) else 'REALTIME_STT_CONNECTION_LOST',
                'message':'Realtime transcription stopped. Unfinished speech was not submitted. Retry the microphone or use push-to-talk in a new call.'})
        finally:
            self.stt_submitted+=adapter.sent_seconds
            if adapter.billed_seconds is not None: self.stt_billed=(self.stt_billed or 0)+adapter.billed_seconds
            self.stt=None

    async def open_stt(self):
        if self.stt_task:
            self.stt_task.cancel(); await asyncio.gather(self.stt_task,return_exceptions=True)
        self.audio_enabled=False; self.utterances.clear(); self.index=0; self.next_final=0; self.current_utterance=None; self.frame_seq=-1; self.expected=None
        while not self.frames.empty(): self.frames.get_nowait(); self.frames.task_done()
        self.stt_task=asyncio.create_task(self.stt_loop())

    async def transcript(self,event):
        index=event.get('utterance_idx')
        utterance=self.utterances.get(index)
        if not utterance or utterance.get('invalid') or utterance.get('accepted'): return
        text=event.get('text','').strip()
        if event['event']=='transcript.partial':
            await self.send({'type':'transcript_partial','utterance_id':utterance['id'],'text':text,'language':event.get('language')})
            return
        if event['event']!='transcript.final': return
        # Manual endpointing promises one full final per utterance. Buffer an
        # early final until the browser boundary; later voice requires a newer
        # final rather than executing a truncated instruction.
        prior=utterance.get('final_event')
        if prior and prior!=event:
            old,new=prior.get('text',''),event.get('text','')
            if new.startswith(old): pass  # Cumulative corrected final.
            else:
                try: contiguous=float(event['start_s'])>=float(prior['end_s'])
                except (KeyError,TypeError,ValueError): contiguous=False
                if contiguous: event={**event,'text':old+' '+new}
                else:
                    utterance['invalid']=True
                    await self.error('STT_FINAL_CONFLICT','Conflicting final transcripts; this speech was not processed. Please repeat the complete request.')
                    await self.drain_finals(); return
        utterance['final_event']=event
        utterance['final_voiced_ms']=utterance.get('voiced_ms',0)
        utterance['finalized_at']=monotonic()
        await self.drain_finals()

    async def drain_finals(self):
        while self.next_final in self.utterances:
            utterance=self.utterances[self.next_final]
            if utterance.get('accepted') or utterance.get('invalid'):
                self.next_final+=1; continue
            event=utterance.get('final_event')
            if not utterance.get('ended_at') or not event: return
            if utterance.get('voiced_ms',0)>utterance.get('final_voiced_ms',0): return
            await self.accept_final(utterance,event)
            self.next_final+=1

    async def accept_final(self,utterance,event):
        text=event.get('text','').strip()
        utterance['accepted']=True
        if not text or not any(char.isalnum() for char in text) or utterance.get('voiced_ms',0)<self.options.min_speech_ms:
            await self.send({'type':'transcript_discarded','utterance_id':utterance['id'],'reason':'no_speech'})
            return
        try: probability=float(event.get('language_confidence'))
        except (TypeError,ValueError): probability=None
        utterance.update(text=text,language=event.get('language'),probability=probability,queued_at=monotonic())
        if self.turns.full():
            await self.send({'type':'transcript_final','utterance_id':utterance['id'],'text':text,'queued':False})
            await self.error('TURN_QUEUE_FULL','Your speech was transcribed but not processed. Wait, then repeat this request; earlier accepted requests remain queued.')
            return
        if self.active and not self.active.cancelled.is_set(): await self.interrupt()
        await self.turns.put(dict(utterance))
        await self.send({'type':'transcript_final','utterance_id':utterance['id'],'text':text,'queued':True,'queued_count':self.turns.qsize()})

    async def delivery(self,message):
        response=self.published.get(message.response_id)
        if not response or message.generation!=response['generation']: return
        if (message.generation!=self.epoch or message.response_id!=self.response_id) and message.status!='interrupted':
            await self.send({'type':'stale_event','event':'delivery'}); return
        summary=response.get('summary') if response['code'] in {'SUMMARY_PLAYING','CORRECTED_SUMMARY'} else None
        if message.status in {'displayed','completed'} and summary!= (message.summary.model_dump() if message.summary else None):
            await self.error('STALE_REVIEW','That presentation does not match the current response.'); return
        stream=self.runtime.streams.get(message.response_id)
        if message.status=='completed' and (not stream or not stream.complete): return
        self.controller.delivery.update(message.response_id,displayed=message.status=='displayed',
            started=message.status=='started',completed=message.status=='completed',
            interrupted=message.status=='interrupted',consumed_ms=message.consumed_ms)
        if summary:
            accepted=False
            from app.orders import OrderError
            try:
                if message.status=='displayed' and self.runtime.settings.order_review_mode=='display_or_audio':
                    accepted=await asyncio.to_thread(self.controller.engine.review_displayed,self.token,message.summary)
                elif message.status=='completed':
                    accepted=await asyncio.to_thread(self.controller.engine.playback_finished,self.token,message.summary)
            except OrderError: accepted=False  # A concurrent correction/commit made this review stale.
            await self.send({'type':'review_accepted','response_id':message.response_id,'accepted':accepted,
                'state':self.controller.engine.session_state(self.token)['state']})

    async def control(self,message):
        if isinstance(message,(DuplexStart,DuplexInbound)):
            if self.token or self.runtime.owner is not None:
                await self.error('CALL_BUSY','End the active call before starting another.'); return
            self.runtime.owner=self
            opened=await asyncio.to_thread(self.controller.start_inbound,message.account_token,language=message.language) if isinstance(message,DuplexInbound) else await asyncio.to_thread(self.controller.start_call,message.contact_id,language=message.language,callback_id=message.callback_id)
            self.token=opened.pop('token')
            self.agent_task=asyncio.create_task(self.agent_worker())
            await self.publish(opened)
            await self.open_stt(); return
        if not self.token:
            await self.error('START_REQUIRED','Start a call first.'); return
        if isinstance(message,DuplexEnd):
            self.ending=True; self.opt_out=message.type=='opt_out'
            if self.active: await asyncio.to_thread(self.active.cancel)
            self.epoch+=1; self.runtime.clear_streams(); return
        if isinstance(message,Interrupt):
            if message.reason=='speech' and self.current_utterance is None:
                await self.send({'type':'stale_event','event':'interrupt','generation':self.epoch}); return
            await self.interrupt(message.reason); return
        if isinstance(message,Delivery): await self.delivery(message); return
        if isinstance(message,Snapshot): await self.snapshot(); return
        if isinstance(message,RetrySTT): await self.open_stt(); return
        if isinstance(message,Mute):
            if message.muted:
                self.audio_enabled=False
                unfinished=[item['id'] for item in self.utterances.values() if not item.get('accepted')]
                for item in self.utterances.values():
                    if not item.get('accepted'): item['invalid']=True
                if self.stt_task:
                    self.stt_task.cancel(); await asyncio.gather(self.stt_task,return_exceptions=True)
                await self.send({'type':'microphone','status':'muted','unprocessed_utterance_ids':unfinished})
            else: await self.open_stt()
            return
        if not self.audio_enabled: return
        if isinstance(message,SpeechStart):
            if any(item['id']==message.utterance_id for item in self.utterances.values()):
                await self.send({'type':'stale_event','event':'speech_start'}); return
            if self.current_utterance is not None or len(self.utterances)>=1000:
                await self.error('AUDIO_SEQUENCE','Finish the current utterance first.'); return
            self.current_utterance=self.index
            self.utterances[self.index]={'id':message.utterance_id,'started_at':monotonic()-message.pre_roll_ms/1000,'samples':0}
            self.index+=1
            await self.forward_audio('speech_start'); return
        utterance=self.utterances.get(self.current_utterance)
        if not utterance or utterance['id']!=message.utterance_id:
            await self.error('AUDIO_SEQUENCE','Audio does not match the active utterance.'); return
        if isinstance(message,AudioFrame):
            if message.seq!=self.frame_seq+1:
                utterance['invalid']=True
                await self.error('AUDIO_SEQUENCE','Audio frames were missing or duplicated. This utterance will not be processed.'); return
            self.frame_seq=message.seq; self.expected=message; return
        if isinstance(message,SpeechEnd):
            utterance['ended_at']=monotonic(); self.current_utterance=None
            utterance['endpointing_seconds']=message.endpointing_ms/1000 if message.endpointing_ms is not None else None
            await self.forward_audio('speech_end')
            await self.drain_finals()

    async def forward_audio(self,event,pcm=None):
        if self.frames.full():
            for item in self.utterances.values():
                if not item.get('accepted'): item['invalid']=True
            self.audio_enabled=False
            await self.send({'type':'degraded','message':'Audio backpressure interrupted unfinished speech; it was not submitted. Retry the microphone.'})
            return
        self.frames.put_nowait((event,pcm))

    async def audio(self,pcm):
        header,self.expected=self.expected,None
        if not header or len(pcm)!=header.nbytes:
            if self.current_utterance is not None: self.utterances[self.current_utterance]['invalid']=True
            await self.error('INVALID_FRAME','Incomplete audio; this utterance will not be processed.'); return
        utterance=self.utterances.get(self.current_utterance)
        if not utterance or utterance.get('invalid') or not self.audio_enabled: return
        utterance['samples']+=len(pcm)//2
        from array import array
        samples=array('h',pcm)
        if (sum(value*value for value in samples)/len(samples))**.5/32768>=.003:
            utterance['voiced_ms']=utterance.get('voiced_ms',0)+len(pcm)/32
        if utterance['samples']>16000*31:
            utterance['invalid']=True; await self.error('UTTERANCE_TOO_LONG','Please pause after shorter requests.'); return
        await self.forward_audio('audio_input',pcm)

    async def run(self):
        writer=asyncio.create_task(self.writer()); self.opt_out=False
        try:
            while not self.ending:
                frame=await self.ws.receive()
                if frame['type']=='websocket.disconnect': self.connected=False; break
                if frame.get('bytes') is not None: await self.audio(frame['bytes']); continue
                raw=frame.get('text','')
                if len(raw)>8192: break
                try: message=DUPLEX_CONTROL.validate_json(raw)
                except ValidationError:
                    await self.error('INVALID_MESSAGE','Invalid duplex control.'); continue
                await self.control(message)
        except (WebSocketDisconnect,RuntimeError): self.connected=False
        except Exception:
            with suppress(Exception): await self.error('DUPLEX_UNAVAILABLE','The hands-free session could not continue. Your recorded operations are preserved.')
        finally:
            with CancelScope(shield=True): await self.close(writer)

    async def close(self,writer):
        self.ending=True; self.audio_enabled=False; self.epoch+=1; self.runtime.clear_streams()
        if self.active: await asyncio.to_thread(self.active.cancel)
        if self.stt_task:
            self.stt_task.cancel(); await asyncio.gather(self.stt_task,return_exceptions=True)
        # Do not cancel the synchronous business thread. Settle it first.
        if self.agent_task:
            if self.active:
                while self.active: await asyncio.sleep(.02)
            self.agent_task.cancel(); await asyncio.gather(self.agent_task,return_exceptions=True)
        if self.token:
            response=await asyncio.to_thread(self.controller.opt_out,self.token) if self.opt_out else await asyncio.to_thread(self.controller.end_call,self.token,reason='ended' if self.connected else 'disconnected')
            with suppress(Exception):
                await self.send({'type':'ended','response':response,'speech_usage':self.speech_usage(),
                    'unprocessed_utterance_ids':[item['id'] for item in list(self.turns._queue)]})
                await asyncio.wait_for(self.outgoing.join(),2)
        if self.runtime.owner is self: self.runtime.owner=None
        writer.cancel(); await asyncio.gather(writer,return_exceptions=True)
        with suppress(Exception): await self.ws.close()
