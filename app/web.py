"""Single-call localhost transport. Model work never blocks the control reader."""
import asyncio
from anyio import CancelScope
from contextlib import suppress
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Request, HTTPException, Query
from fastapi.responses import FileResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.database import connection
from app.orders import OrderError
from app.settings import load_settings
from app.voice import configured_voice, VoiceConversation, VoiceError, validate_pcm, spoken_reply
from app.speech_stream import SpeechStream
from app.web_protocol import CONTROL, Start, InboundStart, InboundAccount, Audio, Played, ReviewDisplayed, ReplyDisplayed, Stop, End, OptOut


STATIC = Path(__file__).parent/'static'


class BrowserCall:
    def __init__(self, ws, runtime):
        self.ws, self.runtime = ws, runtime
        self.controller, self.voice = runtime.controller, runtime.voice
        self.service = VoiceConversation(self.controller,self.voice)
        self.token = None
        self.job = None
        self.execution = None
        self.pending_delivery={}; self.recovered_receipts=set()
        self.epoch = 0
        self.expected = None
        self.outstanding = None
        self.connected = True
        self.ending = False
        self.opt_out_requested = False
        self.cancel_pending_preference = False
        self.send_lock = asyncio.Lock()
        self.initial_speech_usage = self.voice.usage() if callable(getattr(self.voice, 'usage', None)) else {}

    def speech_usage(self):
        current = self.voice.usage() if callable(getattr(self.voice, 'usage', None)) else {}
        return {key: round(max(0, value - self.initial_speech_usage.get(key, 0)), 3)
                for key, value in current.items()}

    @property
    def busy(self):
        return self.job is not None and not self.job.done()

    async def send(self, payload, audio=None):
        if not self.connected:
            return
        async with self.send_lock:
            await self.ws.send_json(payload)
            if audio is not None:
                await self.ws.send_bytes(audio)

    async def error(self, code, message):
        await self.send({'type':'error','code':code,'message':message,'speech_usage':self.speech_usage()})

    async def recover_undelivered(self,response):
        receipts=[r for r in response.get('mutation_receipts',[]) if r['mutation_id'] not in self.recovered_receipts]
        if receipts and not self.controller.delivery.get(response.get('response_id')).get('presented_at'):
            await asyncio.to_thread(self.controller.engine.record_mutation_status,self.token,'mutation_ack_recovered',receipts)
            self.recovered_receipts.update(r['mutation_id'] for r in receipts)

    def register_delivery(self,response,epoch):
        response={**response,'response_id':response.get('response_id') or uuid4().hex,'generation':epoch}
        key=response['response_id']
        if not self.controller.delivery.get(key): self.controller.delivery.generated(key,epoch)
        self.pending_delivery[key]=response
        while len(self.pending_delivery)>40: self.pending_delivery.pop(next(iter(self.pending_delivery)))
        return response

    def cancel_summary(self):
        # Stopping an ordinary answer must not erase a previously completed
        # readback. An unfinished/replayed full readback remains cancellable.
        if self.token and self.controller.engine.session_state(self.token)['state'] == 'SUMMARY_PLAYING':
            self.controller.stop_playback(self.token)

    async def stopped(self):
        if self.cancel_pending_preference and self.token:
            await asyncio.to_thread(self.controller.cancel_preference,self.token)
        self.cancel_pending_preference = False
        await asyncio.to_thread(self.cancel_summary)
        response = await asyncio.to_thread(self.controller.snapshot,self.token) if self.token else None
        await self.send({'type':'stopped','epoch':self.epoch,'ready':True,'response':response,'speech_usage':self.speech_usage()})

    async def publish(self, reply, epoch):
        if epoch != self.epoch or self.ending:
            return
        audio_id = reply.response['response_id']
        # Only a full summary response may offer a completion event.
        summary = reply.response.get('summary') if reply.response['code'] in {'SUMMARY_PLAYING','CORRECTED_SUMMARY'} else None
        self.outstanding = {'audio_id':audio_id,'summary':summary,'session_id':reply.response['session_id']}
        await self.send({'type':'audio_reply','epoch':epoch,'audio_id':audio_id,
                         'nbytes':len(reply.audio),'response':reply.response,
                         'transcript':reply.transcript,'timings':reply.timings,'speech_usage':self.speech_usage()},reply.audio)

    async def publish_stream(self, response, transcript, timings, epoch):
        if epoch != self.epoch or self.ending:
            return
        self.runtime.clear_streams()
        audio_id = response['response_id']
        response = {**response, 'spoken_reply': spoken_reply(response), 'modality': 'voice', 'voice_validated': False}
        stream = SpeechStream(self, audio_id, response, epoch)
        self.runtime.streams[audio_id] = stream
        summary = response.get('summary') if response['code'] in {'SUMMARY_PLAYING','CORRECTED_SUMMARY'} else None
        self.outstanding = {'audio_id': audio_id, 'summary': summary, 'session_id': response['session_id']}
        await self.send({'type': 'audio_stream', 'epoch': epoch, 'audio_id': audio_id,
                         'url': '/api/audio/' + audio_id, 'response': response,
                         'transcript': transcript, 'timings': timings})

    async def work(self, epoch, *, start=None, pcm=None, input_id=None):
        execution=None
        try:
            if start:
                if isinstance(start,InboundStart):
                    opened=await asyncio.to_thread(self.controller.start_inbound,start.account_token,language=start.language)
                else:
                    opened = await asyncio.to_thread(self.controller.start_call,start.contact_id,language=start.language,callback_id=start.callback_id)
                self.token = opened.pop('token')
                if epoch != self.epoch or self.ending:
                    return
                response, transcript, timings = opened, None, {}
            else:
                began = perf_counter()
                language = self.controller._settings(self.token)['language']
                transcript = await asyncio.to_thread(self.service.transcribe,self.token,pcm,16000,language)
                transcribed = perf_counter()
                if epoch != self.epoch or self.ending:
                    return
                from app.turn_execution import TurnExecution
                self.execution=TurnExecution(input_id,epoch,enforce_presentation=False)
                execution=self.execution
                loop=asyncio.get_running_loop()
                self.execution.on_phase=lambda phase:asyncio.run_coroutine_threadsafe(
                    self.send({'type':'processing','phase':phase,'epoch':epoch}),loop)
                response = await asyncio.to_thread(self.controller.turn,self.token,transcript['text'],execution=self.execution,
                                                   input_id=input_id,critical_uncertain=transcript['critical_uncertain'],
                                                   detected_language=transcript.get('language'),language_probability=transcript.get('language_probability'))
                timings = {'stt_seconds':transcribed-began,'controller_seconds':perf_counter()-transcribed}
            if epoch != self.epoch or self.ending:
                await self.recover_undelivered(response)
                await self.cancelled_reply(response,transcript,timings,execution,input_id)
                return
            response=self.register_delivery(response,epoch)
            if not self.runtime.settings.tts_enabled:
                audio_id = response['response_id']
                summary = response.get('summary') if response['code'] in {'SUMMARY_PLAYING','CORRECTED_SUMMARY'} else None
                self.outstanding = {'audio_id':audio_id,'summary':summary,'session_id':response['session_id']}
                await self.send({'type':'text_reply','epoch':epoch,'audio_id':audio_id,
                                 'response':{**response,'modality':'text','spoken_reply':None,'tts_disabled':True},
                                 'transcript':transcript,'timings':timings,'speech_usage':self.speech_usage()})
                return
            if getattr(self.voice, 'streaming', False):
                await self.publish_stream(response, transcript, timings, epoch)
                return
            reply = await asyncio.to_thread(self.service.render,self.token,response,transcript=transcript,timings=timings)
            if not start:
                reply.timings['total_seconds'] = perf_counter()-began
            if epoch != self.epoch or self.ending:
                await self.recover_undelivered(response)
                await self.cancelled_reply(response,transcript,reply.timings,execution,input_id)
                return
            await self.publish(reply,epoch)
        except OrderError as exc:
            if epoch == self.epoch and not self.ending:
                await self.error(exc.code,str(exc))
        except Exception:
            # Do not return model traces, local paths, tokens or arbitrary text.
            if epoch == self.epoch and not self.ending:
                await self.error('VOICE_UNAVAILABLE','Speech could not complete. Check provider availability or local model setup, then retry.')
                if self.token:
                    await self.send({'type':'snapshot','response':await asyncio.to_thread(self.controller.snapshot,self.token)})
        finally:
            self.execution=None
            if epoch != self.epoch and not self.ending:
                await self.stopped()
            elif not self.ending:
                await self.send({'type':'ready','epoch':self.epoch})

    async def cancelled_reply(self,response,transcript,timings,execution,input_id):
        for request in response.get('dialogue',{}).get('requests',[]):
            if request.get('status')!='locally_blocked': request['superseded']=True
        await self.send({'type':'turn_cancelled','input_id':input_id,'response':{**response,'reply':'','cancelled':True},
                         'transcript':transcript,'timings':{**timings,**(execution.cancellation_timings() if execution else {})},
                         'speech_usage':self.speech_usage()})

    async def control(self, message):
        if isinstance(message,(Start,InboundStart)):
            if self.token or self.busy or self.runtime.owner is self:
                return await self.error('ALREADY_STARTED','End this call before starting another.')
            if isinstance(message,Start):
                with connection(self.controller.engine.database) as conn:
                    known=conn.execute('SELECT 1 FROM retailers WHERE contact_id=?',(message.contact_id,)).fetchone()
                if not known:
                    return await self.error('UNKNOWN_CONTACT','Choose a server-provided demo contact.')
            if self.runtime.owner is not None:
                return await self.error('CALL_BUSY','Another call is active. End it before starting a new call.')
            self.runtime.owner = self
            self.job = asyncio.create_task(self.work(self.epoch,start=message))
            await self.send({'type':'processing','phase':'starting'})
        elif isinstance(message,(End,OptOut)):
            if isinstance(message,OptOut) and not self.token:
                return await self.error('START_REQUIRED','Start a call first.')
            self.opt_out_requested = isinstance(message,OptOut)
            if self.execution: await asyncio.to_thread(self.execution.cancel)
            self.ending = True
            self.epoch += 1
            self.expected = self.outstanding = None
            self.runtime.clear_streams()
            await self.send({'type':'ending'})
        elif isinstance(message,Stop):
            if self.execution: await asyncio.to_thread(self.execution.cancel)
            self.cancel_pending_preference |= message.reason == 'stop'
            self.epoch += 1
            self.expected = self.outstanding = None
            self.runtime.clear_streams()
            if self.busy:
                await self.send({'type':'stopping','epoch':self.epoch,'ready':False})
            else:
                await self.stopped()
        elif not self.token:
            await self.error('START_REQUIRED','Start a call first.')
        elif isinstance(message,Audio):
            if self.busy or self.expected:
                return await self.error('TURN_BUSY','Wait for the current turn before recording again.')
            for response in list(self.pending_delivery.values()): await self.recover_undelivered(response)
            if self.outstanding:
                self.outstanding = None
                self.runtime.clear_streams()
                await asyncio.to_thread(self.cancel_summary)
            self.expected = message
        elif isinstance(message,ReplyDisplayed):
            if not self.outstanding or message.audio_id!=self.outstanding['audio_id'] or message.session_id!=self.outstanding['session_id']:
                return await self.error('STALE_PRESENTATION','That reply is no longer current.')
            self.controller.delivery.update(message.audio_id,displayed=True)
            await self.send({'type':'reply_presented','audio_id':message.audio_id})
        elif isinstance(message,ReviewDisplayed):
            if self.runtime.settings.order_review_mode != 'display_or_audio' or self.outstanding != message.model_dump(exclude={'type'}):
                return await self.error('STALE_REVIEW','That displayed review is not current.')
            accepted = await asyncio.to_thread(self.controller.engine.review_displayed, self.token, message.summary)
            await self.send({'type':'review_accepted','audio_id':message.audio_id,'accepted':accepted,
                             'state':self.controller.engine.session_state(self.token)['state']})
        elif isinstance(message,Played):
            if self.busy or self.outstanding != message.model_dump(exclude={'type'}):
                return await self.error('STALE_PLAYBACK','That playback event is no longer current.')
            stream = self.runtime.streams.get(message.audio_id)
            if stream and not stream.complete:
                return await self.error('INCOMPLETE_PLAYBACK','The full audio stream has not completed.')
            self.outstanding = None
            accepted = True
            if message.summary:
                accepted = await asyncio.to_thread(self.controller.playback_finished,self.token,message.summary)
            await self.send({'type':'playback_accepted','audio_id':message.audio_id,'accepted':accepted,
                             'state':self.controller.engine.session_state(self.token)['state']})

    async def audio(self, data):
        header, self.expected = self.expected, None
        if not header or len(data) != header.nbytes or self.busy:
            return await self.error('INVALID_AUDIO','Audio must match its header and arrive once, before another turn.')
        validate_pcm(data,16000)
        # Completed readbacks remain valid for the subsequent explicit assent.
        # An unfinished playback was already invalidated at the audio header.
        self.job = asyncio.create_task(self.work(self.epoch,pcm=data,input_id=header.input_id))
        await self.send({'type':'processing','phase':'listening'})

    async def run(self):
        reason = 'disconnected'
        try:
            while not self.ending:
                frame = await self.ws.receive()
                if frame['type']=='websocket.disconnect':
                    self.connected = False
                    break
                if frame.get('bytes') is not None:
                    await self.audio(frame['bytes'])
                elif frame.get('text') is not None:
                    text = frame['text']
                    if len(text)>4096:
                        await self.ws.close(code=1009)
                        self.connected = False
                        break
                    try:
                        message = CONTROL.validate_json(text)
                    except ValidationError:
                        await self.error('INVALID_MESSAGE','Invalid control message.')
                        continue
                    await self.control(message)
            if self.ending:
                reason = 'ended'
        except (WebSocketDisconnect,RuntimeError):
            self.connected = False
        finally:
            self.ending = True
            self.epoch += 1
            self.expected = self.outstanding = None
            self.runtime.clear_streams()
            # Scope cancellation must not abandon a durable close in a worker
            # thread. Drain inference and close before releasing the call lease.
            with CancelScope(shield=True):
                if self.execution: await asyncio.to_thread(self.execution.cancel)
                if self.job:
                    with suppress(Exception):
                        await asyncio.shield(self.job)
                if self.token:
                    if self.opt_out_requested:
                        response = await asyncio.to_thread(self.controller.opt_out,self.token)
                    else:
                        response = await asyncio.to_thread(self.controller.end_call,self.token,reason=reason)
                    with suppress(WebSocketDisconnect,RuntimeError):
                        await self.send({'type':'ended','response':response,'speech_usage':self.speech_usage()})
                if self.runtime.owner is self:
                    self.runtime.owner = None
                if self.connected:
                    with suppress(RuntimeError):
                        await self.ws.close()


class Runtime:
    def __init__(self,controller,voice):
        self.controller, self.voice, self.owner = controller, voice, None
        self.streams = {}

    def clear_streams(self):
        for stream in self.streams.values():
            stream.cancel()
        self.streams.clear()


def create_app(*, settings=None, root=None, controller=None, voice=None, database=None, disposable=False,realtime_factory=None):
    if settings is None:
        settings, root = load_settings()
    root = Path(root).resolve()
    if controller is None:
        from scripts.chat import make_controller
        controller = make_controller(settings,root,database or root/settings.database,settings.llm_provider,scheduled=True)
    runtime = Runtime(controller,voice or configured_voice(settings,root))
    runtime.settings = settings
    runtime.realtime_factory=realtime_factory
    app = FastAPI(title='Marico local call desk',docs_url=None,redoc_url=None,openapi_url=None)
    app.state.runtime = runtime
    app.add_middleware(TrustedHostMiddleware,allowed_hosts=['localhost','127.0.0.1','[::1]'])

    @app.middleware('http')
    async def headers(request,call_next):
        if request.url.path.startswith('/api/demo/'):
            from ipaddress import ip_address
            from fastapi.responses import JSONResponse
            expected=request.url.scheme+'://'+request.headers.get('host','')
            try:
                local=bool(request.client and ip_address(request.client.host).is_loopback)
            except ValueError:
                local=False
            allowed=local and request.headers.get('sec-fetch-site') not in {'cross-site','same-site'} and request.headers.get('origin',expected)==expected
            response=await call_next(request) if allowed else JSONResponse({'detail':'Local operator desk only'},status_code=403)
        else:
            response = await call_next(request)
        response.headers.update({
            'Cache-Control':'no-store', 'X-Content-Type-Options':'nosniff',
            'Referrer-Policy':'no-referrer', 'Permissions-Policy':'microphone=(self)',
            'Content-Security-Policy':"default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self'; connect-src 'self'; media-src 'self' blob:; img-src 'self' data:; worker-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
        })
        return response

    @app.get('/')
    def index():
        return FileResponse(STATIC/'index.html')

    @app.get('/api/audio/{audio_id}')
    async def audio_stream(audio_id: str, request: Request):
        if request.headers.get('sec-fetch-site') in {'cross-site', 'same-site'}:
            raise HTTPException(status_code=403, detail='Use the current call desk')
        stream = runtime.streams.get(audio_id)
        if stream is None or not stream.valid():
            raise HTTPException(status_code=404, detail='Reply audio is no longer available')
        if request.headers.get('range') not in {None, 'bytes=0-'}:
            raise HTTPException(status_code=416, detail='Play the complete reply')
        if stream.complete:
            return Response(bytes(stream.data), media_type='audio/mpeg')
        if stream.started:
            raise HTTPException(status_code=409, detail='This audio stream is already playing')
        # Claim before returning headers so concurrent GETs cannot generate twice.
        stream.started = True
        return StreamingResponse(stream.iterate(), media_type='audio/mpeg')

    @app.get('/api/bootstrap')
    def bootstrap():
        with connection(controller.engine.database) as conn:
            contacts = [dict(row) for row in conn.execute(
                'SELECT r.retailer_id,r.contact_id,r.name,r.distributor_id,p.language,p.calling_window,p.do_not_call FROM retailers r JOIN preferences p USING(retailer_id) ORDER BY r.contact_id')]
            counts = [dict(row) for row in conn.execute('SELECT language,COUNT(*) AS retailers FROM retailers GROUP BY language ORDER BY COUNT(*) DESC,language')]
        now = controller.engine.clock.now().strftime('%H:%M')
        from app.languages import readiness,pipeline_available
        capability_settings=settings if callable(getattr(controller.interpreter,'generate',None)) else settings.model_copy(update={'llm_provider':'local'})
        languages=readiness(capability_settings,[(row['language'],row['retailers']) for row in counts])
        queue = {r['contact_id']:r for r in controller.scheduler.queue(candidate_demo=True)} if controller.scheduler else {}
        for contact in contacts:
            start,end = contact['calling_window'].split('-')
            contact['eligible'] = not contact['do_not_call'] and start <= now < end and pipeline_available(contact['language'],capability_settings,mode='spoken' if settings.tts_enabled else 'microphone')
            if controller.scheduler:
                queued=queue.get(contact['contact_id'])
                if queued:
                    contact['eligible']=queued['eligible']
                    contact['eligibility_reasons']=queued['reason_codes']
                    contact['callback_id']=queued['callback_id'] if queued['eligible'] else None
        default = next((c['contact_id'] for c in contacts if c['contact_id']=='TEST-0063' and c['eligible']),None)
        default = default or next((c['contact_id'] for c in contacts if c['eligible']),'')
        return {'contacts':contacts,'default_contact':default,'simulation_time':controller.engine.clock.now().isoformat(),
                'languages':languages,
                'coverage':{'total':sum(row['retailers'] for row in languages),
                    'microphone_candidates':sum(row['retailers'] for row in languages if row['microphone_available']),
                    'spoken_enabled':sum(row['retailers'] for row in languages if row['spoken_available']),
                    'human_verified':sum(row['retailers'] for row in languages if row['human_verified'])},
                'verified_languages':settings.verified_languages,'voice_validated':False,
                'interpreter':controller.interpreter.name,'api_cost_inr':None if (settings.llm_provider!='local' or settings.stt_provider!='local' or settings.tts_provider!='local') else 0,'single_call':True,
                'llm_model':getattr(getattr(controller.interpreter,'settings',None),'model',None),
                'order_review_mode':settings.order_review_mode,
                'duplex':settings.duplex.model_dump(),
                'speech':{'stt':settings.stt_provider,'tts':settings.tts_provider if settings.tts_enabled else 'disabled',
                          'streaming':bool(getattr(runtime.voice,'streaming',False))},
                'database_mode':'disposable' if disposable else 'persistent',
                'inbound':{'enabled':controller.inbound is not None,'accounts':controller.inbound.accounts() if controller.inbound else [],
                           'authentication':'server-issued simulated account session; not production authentication'}}

    @app.post('/api/inbound/account')
    def inbound_account(account: InboundAccount,request: Request):
        expected=request.url.scheme+'://'+request.headers.get('host','')
        if request.headers.get('origin')!=expected:
            raise HTTPException(status_code=403,detail='Use this local desk to select a simulated account')
        if controller.inbound is None:
            raise HTTPException(status_code=403,detail='Inbound assistance is disabled')
        try:
            return controller.inbound.issue(account.account_id)
        except OrderError as exc:
            raise HTTPException(status_code=400,detail=str(exc)) from None

    @app.get('/api/schedule')
    def schedule():
        if controller.scheduler is None:
            return {'enabled':False,'mode':'isolated_diagnostic','candidates':[],'verified_eligible':0}
        verified=controller.scheduler.queue()
        candidates=controller.scheduler.queue(candidate_demo=True)
        return {'enabled':True,'mode':'manual_candidate_demo','candidates':candidates,
                'verified_eligible':sum(r['eligible'] for r in verified),
                'verified_total':len(verified),'simulation_time':controller.engine.clock.now().isoformat(),
                'automatic_outreach':False,
                'language_review_pending':not bool(settings.verified_languages)}

    # Separate operator read model. It has no credentials, writes or agent tools.
    from app.demo_read_model import DemoReadModel
    demo = DemoReadModel(controller.engine)

    @app.get('/api/demo/summary')
    def demo_summary():
        return {**demo.summary(), 'database_mode':'disposable' if disposable else 'persistent'}

    @app.get('/api/demo/orders/{order_id}')
    def demo_order(order_id: str):
        result=demo.order(order_id)
        if result is None: raise HTTPException(status_code=404,detail='Order not found')
        return result

    @app.get('/api/demo/retailers/{retailer_id}')
    def demo_retailer(retailer_id: str):
        result=demo.retailer(retailer_id)
        if result is None: raise HTTPException(status_code=404,detail='Retailer not found')
        return result

    @app.get('/api/demo/exceptions')
    def demo_exceptions(limit: int=Query(50,ge=1,le=100),offset: int=Query(0,ge=0,le=100000)):
        return demo.exceptions(limit=limit,offset=offset)

    @app.get('/api/demo/system')
    def demo_system():
        from scripts.commercial_model import economics,capacity
        policy=getattr(controller.scheduler,'policy',None)
        return {'economics':economics(),'capacity':capacity(),'scenarios':demo.scenarios(),
                'contact_policy':policy.model_dump() if policy else settings.contact_policy.model_dump()}

    @app.get('/api/demo/{kind}')
    def demo_listing(kind: str,limit: int=Query(50,ge=1,le=100),offset: int=Query(0,ge=0,le=100000),
                     distributor: str=Query('',max_length=40),retailer: str=Query('',max_length=40),session: str=Query('',max_length=80)):
        if kind not in {'orders','inventory','retailers','events'}:
            raise HTTPException(status_code=404,detail='Unknown projection')
        return demo.listing(kind,limit=limit,offset=offset,distributor=distributor,retailer=retailer,session=session)

    @app.get('/health')
    def health():
        status = getattr(controller.interpreter,'status',None)
        return {'status':'ok','mode':settings.llm_provider,'model_readiness':'not_probed','voice_validated':False,
                'provider_status':status() if callable(status) else None,'latency':settings.latency.model_dump()}

    @app.websocket('/ws')
    async def websocket(ws: WebSocket):
        # Exact same-origin protection, including port, against drive-by use of
        # this local simulator. No credentials in query strings or browser state.
        origin = ws.headers.get('origin')
        expected = ('https' if ws.url.scheme=='wss' else 'http')+'://'+ws.headers.get('host','')
        if origin != expected:
            await ws.close(code=1008)
            return
        await ws.accept()
        await BrowserCall(ws,runtime).run()

    @app.websocket('/ws/duplex')
    async def duplex_socket(ws: WebSocket):
        expected=('https' if ws.url.scheme=='wss' else 'http')+'://'+ws.headers.get('host','')
        if not settings.duplex.enabled or ws.headers.get('origin')!=expected:
            await ws.close(code=1008); return
        await ws.accept()
        from app.duplex import DuplexSession
        await DuplexSession(ws,runtime).run()

    app.mount('/static',StaticFiles(directory=STATIC),name='static')
    return app
