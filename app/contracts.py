"""Shared contracts. The controller, never the model, owns commit authority."""
from enum import StrEnum
from typing import Literal, Protocol
from pydantic import BaseModel, ConfigDict, Field, model_validator


class State(StrEnum):
    IDENTITY = "IDENTITY"
    PERMISSION = "PERMISSION"
    DISCOVERY = "DISCOVERY"
    SUMMARY_PLAYING = "SUMMARY_PLAYING"
    AWAITING_CONFIRMATION = "AWAITING_CONFIRMATION"
    CLOSED = "CLOSED"


class ActionProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["identity_yes", "identity_no", "permission", "set_quantity", "add_quantity", "remove_item", "catalogue", "history", "retailer_stock", "recommend", "summary", "confirm", "decline", "callback", "complaint", "escalate", "do_not_call", "insight", "language", "preference", "confirm_preference", "reject_sku", "clarify"]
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
    mode: Literal["outbound", "inbound_assistance"]
    language: str = "English"
    state: State = State.IDENTITY
    verified: bool = False


class SummaryPlayback(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    version: int = Field(ge=1)
    utterance_id: str = Field(min_length=1, max_length=80)
    generation: int = Field(ge=1)


class CartEdit(BaseModel):
    """Exact SKU and sellable units; ambiguity must be resolved before this tool."""
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    operation: Literal["set", "add", "remove"] = "set"
    sku_id: str = Field(pattern=r"^P\d{3}$")
    quantity: int | None = Field(default=None, ge=1, le=100000)
    unit: str = Field(default="sellable_unit", min_length=1, max_length=40)

    @model_validator(mode="after")
    def validate_quantity(self):
        if self.operation != "remove" and self.quantity is None:
            raise ValueError("An exact positive quantity is required")
        if self.operation == "remove" and self.quantity is not None:
            raise ValueError("Remove targets the whole SKU line; do not supply a quantity")
        return self


class CartLine(BaseModel):
    model_config = ConfigDict(frozen=True)
    sku_id: str
    product_name: str
    pack_size: str
    selling_unit: str
    quantity: int
    unit_price_paise: int
    line_total_paise: int


class Cart(BaseModel):
    model_config = ConfigDict(frozen=True)
    version: int
    lines: list[CartLine] = Field(default_factory=list)
    total_paise: int


class OrderSummary(BaseModel):
    model_config = ConfigDict(frozen=True)
    playback: SummaryPlayback
    cart: Cart
    text: str


class ConfirmationEvidence(BaseModel):
    """Controller input. A model's action='confirm' alone is never sufficient."""
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)
    playback: SummaryPlayback
    transcript: str = Field(min_length=1, max_length=500)
    input_id: str = Field(min_length=1, max_length=100)
    semantic_decision_id: str | None = Field(default=None, min_length=1, max_length=80)


class RecommendationEvidence(BaseModel):
    model_config = ConfigDict(extra='forbid',strict=True)
    sku_id: str = Field(pattern=r'^P\d{3}$')
    proposed_units: int | None = Field(default=None,ge=1)
    availability: int = Field(ge=0)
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
