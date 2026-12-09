"""Bounded controls; no client retailer/session credential or text-action tools."""
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from app.contracts import SummaryPlayback
from app.languages import ActiveLanguage


class Control(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class Start(Control):
    type: Literal['start']
    contact_id: str = Field(pattern=r'^TEST-\d{4}$')
    language: ActiveLanguage | None = None
    callback_id: str | None = Field(default=None,pattern=r'^CB-[a-f0-9]{32}$')


class Audio(Control):
    type: Literal['audio']
    input_id: str = Field(pattern=r'^[a-zA-Z0-9_-]{1,80}$')
    sample_rate: Literal[16000]
    nbytes: int = Field(ge=1600,le=960000,multiple_of=2)


class InboundAccount(Control):
    account_id: str = Field(pattern=r'^DEMO-\d{4}$')


class InboundStart(Control):
    type: Literal['start_inbound']
    account_token: str = Field(pattern=r'^[A-Za-z0-9_-]{43}$')
    language: ActiveLanguage | None = None


class Played(Control):
    type: Literal['playback_finished']
    audio_id: str = Field(pattern=r'^[a-f0-9]{32}$')
    session_id: str = Field(pattern=r'^[a-f0-9]{32}$')
    summary: SummaryPlayback | None = None


class Stop(Control):
    type: Literal['stop']
    reason: Literal['stop','barge_in'] = 'stop'


class ReviewDisplayed(Played):
    type: Literal['review_displayed']
    summary: SummaryPlayback


class ReplyDisplayed(Control):
    type: Literal['reply_displayed']
    audio_id: str = Field(pattern=r'^[a-f0-9]{32}$')
    session_id: str = Field(pattern=r'^[a-f0-9]{32}$')


class End(Control):
    type: Literal['end']


class OptOut(Control):
    type: Literal['opt_out']


CONTROL = TypeAdapter(Annotated[Start | InboundStart | Audio | Played | ReviewDisplayed | ReplyDisplayed | Stop | End | OptOut,Field(discriminator='type')])


class DuplexStart(Start):
    type: Literal['start']
    v: Literal[1]

class DuplexInbound(InboundStart):
    v: Literal[1]

class DuplexControl(Control):
    v: Literal[1]

class SpeechStart(DuplexControl):
    type: Literal['speech_start']
    utterance_id: str = Field(pattern=r'^[a-zA-Z0-9_-]{1,80}$')
    pre_roll_ms: int = Field(default=300,ge=0,le=300)

class SpeechEnd(DuplexControl):
    type: Literal['speech_end']
    utterance_id: str = Field(pattern=r'^[a-zA-Z0-9_-]{1,80}$')
    endpointing_ms: float | None = Field(default=None,ge=0,le=5000)

class AudioFrame(SpeechEnd):
    type: Literal['frame']
    seq: int = Field(ge=0)
    nbytes: Literal[640,1280]

class Interrupt(DuplexControl):
    type: Literal['interrupt']
    reason: Literal['manual','speech'] = 'manual'
    response_id: str | None = Field(default=None,pattern=r'^[a-f0-9]{32}$')

class Delivery(DuplexControl):
    type: Literal['delivery']
    response_id: str = Field(pattern=r'^[a-f0-9]{32}$')
    generation: int = Field(ge=0)
    status: Literal['displayed','started','completed','interrupted']
    consumed_ms: int = Field(default=0,ge=0,le=600000)
    summary: SummaryPlayback | None = None

class Mute(DuplexControl):
    type: Literal['mute']
    muted: bool

class DuplexEnd(DuplexControl):
    type: Literal['end','opt_out']

class Snapshot(DuplexControl):
    type: Literal['snapshot']

class RetrySTT(DuplexControl):
    type: Literal['retry_stt']

DUPLEX_CONTROL=TypeAdapter(Annotated[DuplexStart | DuplexInbound | SpeechStart | SpeechEnd | AudioFrame | Interrupt | Delivery | Mute | DuplexEnd | Snapshot | RetrySTT,Field(discriminator='type')])
