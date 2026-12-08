"""Model proposals describe meaning; they never contain account or write authority."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.contracts import ActionProposal


class DialogueAction(ActionProposal):
    # An exact excerpt lets the existing product/number validators check each
    # requested item independently, including multi-item utterances.
    source_text: str = Field(min_length=1, max_length=1000)


class DialogueDecision(BaseModel):
    model_config = ConfigDict(extra='forbid')
    actions: list[DialogueAction] = Field(default_factory=list, max_length=4)
    assent: Literal['affirmative', 'negative', 'conditional', 'unclear'] = 'unclear'
    conversational_goal: str = Field(default='', max_length=200)


class DialogueReply(BaseModel):
    model_config = ConfigDict(extra='forbid')
    text: str = Field(min_length=1, max_length=700)


class OpeningMeaning(BaseModel):
    model_config = ConfigDict(extra='forbid')
    identity: Literal['confirmed','denied','unclear']
    permission: Literal['granted','refused','unclear']
    intent: Literal['none','question','order','callback','handoff','complaint','do_not_call','language']
    language: str | None = Field(default=None,max_length=30)
    callback_at: str | None = Field(default=None,max_length=60)
    conversational_goal: str = Field(default='',max_length=200)


class ApprovalMeaning(BaseModel):
    model_config = ConfigDict(extra='forbid')
    meaning: Literal['approve','refuse','change','conditional','question','unclear']
    conversational_goal: str = Field(default='',max_length=200)
