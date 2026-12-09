"""One browser utterance: progressive audio, bounded replay cache and EOF gate."""
import asyncio
from contextlib import aclosing
from threading import Event
from time import perf_counter

from anyio import CancelScope


class SpeechStream:
    def __init__(self, call, audio_id, response, epoch):
        self.call, self.audio_id, self.response, self.epoch = call, audio_id, response, epoch
        self.cancelled = Event()
        self.started = self.complete = False
        self.data = bytearray()
        self.iterator_task=None

    def valid(self):
        return (not self.cancelled.is_set() and self.call.connected
                and not self.call.ending and self.epoch == self.call.epoch)

    def cancel(self):
        self.cancelled.set()
        self.complete = False
        self.data.clear()
        if self.iterator_task and not self.iterator_task.done():
            try: current=asyncio.current_task()
            except RuntimeError: current=None
            if self.iterator_task is not current:
                self.iterator_task.get_loop().call_soon_threadsafe(self.iterator_task.cancel)

    async def iterate(self):
        self.iterator_task=asyncio.current_task()
        self.started = True
        started = perf_counter()
        first_chunk = None
        completed = False
        try:
            async with aclosing(self.call.voice.stream_synthesize(
                    self.response['spoken_reply'], self.response['language'], cancelled=self.cancelled)) as chunks:
                async for chunk in chunks:
                    if not self.valid():
                        return
                    if not chunk:
                        continue
                    if len(self.data) + len(chunk) > 10 * 1024 * 1024:
                        raise ValueError('Audio memory limit')
                    if first_chunk is None:
                        first_chunk = perf_counter() - started
                    self.data.extend(chunk)
                    yield chunk
            if not self.valid() or not self.data:
                return
            self.complete = completed = True
            await self.call.send({'type': 'audio_stream_complete', 'audio_id': self.audio_id,
                'epoch': self.epoch, 'nbytes': len(self.data),
                'timings': {'tts_first_chunk_seconds': first_chunk,
                            'tts_complete_seconds': perf_counter() - started},
                'speech_usage': self.call.speech_usage()})
        except asyncio.CancelledError:
            raise
        except Exception:
            # No raw provider response or credential can escape this boundary.
            pass
        finally:
            if not completed:
                with CancelScope(shield=True):
                    try:
                        if self.valid():
                            await asyncio.to_thread(self.call.service.failed, self.call.token, self.response)
                            await self.call.error('SPEECH_STREAM_FAILED', 'Reply audio did not finish. Please request a fresh reply or full order readback.')
                            await self.call.send({'type': 'snapshot', 'response': await asyncio.to_thread(self.call.controller.snapshot, self.call.token)})
                    finally:
                        self.cancel()
