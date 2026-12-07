"""Shared contracts. The controller, never the model, owns commit authority."""
from enum import StrEnum
from typing import Literal, Protocol
from pydantic import BaseModel, ConfigDict, Field


class State(StrEnum):
    IDENTITY = "IDENTITY"
    PERMISSION = "PERMISSION"
    DISCOVERY = "DISCOVERY"
    SUMMARY_PLAYING = "SUMMARY_PLAYING"
    AWAITING_CONFIRMATION = "AWAITING_CONFIRMATION"
    CLOSED = "CLOSED"


class ActionProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["identity_yes", "identity_no", "permission", "set_quantity", "add_quantity", "remove_item", "catalogue", "history", "recommend", "summary", "confirm", "decline", "callback", "complaint", "escalate", "do_not_call", "insight", "language", "preference", "confirm_preference", "reject_sku", "clarify"]
    sku_hint: str | None = Field(default=None, max_length=120)
    quantity: int | None = Field(default=None, ge=1, le=100000, strict=True)
    unit: str | None = Field(default=None, max_length=40)
    language: str | None = Field(default=None, max_length=30)
    callback_at: str | None = Field(default=None, max_length=60)
    preference_key: str | None = Field(default=None, max_length=40)
    preference_value: str | None = Field(default=None, max_length=80)
    note: str | None = Field(default=None, max_length=300)


class SessionContext(BaseModel):
    session_id: str
    retailer_id: str
    distributor_id: str
    mode: Literal["outbound", "inbound"]
    language: str = "English"
    state: State = State.IDENTITY
    verified: bool = False


class SummaryPlayback(BaseModel):
    version: int
    utterance_id: str
    generation: int


class RecommendationEvidence(BaseModel):
    sku_id: str
    proposed_units: int
    availability: int
    urgency: float | None = None
    policy_name: str = "historical_mean"
    reason_codes: list[str] = Field(default_factory=list)
    own_history: dict = Field(default_factory=dict)
    clarification_required: bool = False
    assumptions: list[str] = Field(default_factory=list)


class ToolResult(BaseModel):
    status: str
    facts: dict = Field(default_factory=dict)
    reason_codes: list[str] = Field(default_factory=list)


class VoiceProvider(Protocol):
    def transcribe(self, pcm: bytes, sample_rate: int, language: str) -> dict: ...
    def synthesize(self, text: str, language: str) -> bytes: ...
