"""Bounded controls; no client retailer/session credential or text-action tools."""
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

from app.contracts import SummaryPlayback


class Control(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class Start(Control):
    type: Literal['start']
    contact_id: str = Field(pattern=r'^TEST-\d{4}$')
    language: Literal['English','Hindi']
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
    language: Literal['English','Hindi']


class Played(Control):
    type: Literal['playback_finished']
    audio_id: str = Field(pattern=r'^[a-f0-9]{32}$')
    session_id: str = Field(pattern=r'^[a-f0-9]{32}$')
    summary: SummaryPlayback | None = None


class Stop(Control):
    type: Literal['stop']


class End(Control):
    type: Literal['end']


CONTROL = TypeAdapter(Annotated[Start | InboundStart | Audio | Played | Stop | End,Field(discriminator='type')])
