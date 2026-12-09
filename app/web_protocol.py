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


class End(Control):
    type: Literal['end']


class OptOut(Control):
    type: Literal['opt_out']


CONTROL = TypeAdapter(Annotated[Start | InboundStart | Audio | Played | ReviewDisplayed | Stop | End | OptOut,Field(discriminator='type')])
