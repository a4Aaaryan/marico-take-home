"""Validated project settings. All relative paths resolve against the config file."""
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Features(BaseModel):
    model_config = ConfigDict(extra="forbid")
    memory: bool = False
    inbound: bool = False
    stock_updates: bool = False


class DuplexSettings(BaseModel):
    model_config=ConfigDict(extra='forbid')
    enabled: bool = False
    frame_ms: Literal[20,40] = 20
    silence_ms: int = Field(default=1200,ge=500,le=1200)
    grace_ms: int = Field(default=200,ge=100,le=400)
    min_speech_ms: int = Field(default=120,ge=80,le=250)
    barge_ms: int = Field(default=240,ge=180,le=400)
    max_utterance_ms: int = Field(default=30000,ge=5000,le=30000)
    turn_queue: int = Field(default=4,ge=1,le=8)


class LatencySettings(BaseModel):
    model_config=ConfigDict(extra='forbid')
    instrumentation: bool = True
    compact_context: bool = False
    tool_subsets: bool = False
    cart_batch: bool = False
    cart_ack: bool = False
    soft_target_seconds: float = Field(default=8,ge=1,le=60)


class Speech(BaseModel):
    model_config = ConfigDict(extra='forbid')
    cpu_threads: int = Field(default=4, strict=True, ge=1, le=16)
    beam_size: int = Field(default=3, strict=True, ge=1, le=5)
    hindi_voice: Literal['hf_alpha','hf_beta','hm_omega','hm_psi'] = 'hf_alpha'


class SarvamSpeech(BaseModel):
    model_config = ConfigDict(extra='forbid')
    stt_model: Literal['saaras:v4'] = 'saaras:v4'
    tts_model: Literal['bulbul:v4-flash'] = 'bulbul:v4-flash'
    mode: Literal['transcribe','codemix'] = 'codemix'
    auto_detect: bool = True
    english_speaker: str = Field(default='simran_en_customer', pattern=r'^[a-z_]+$')
    hindi_speaker: str = Field(default='simran_enhi_customer', pattern=r'^[a-z_]+$')
    speakers: dict[str,str] = Field(default_factory=dict,description='Optional per-language Bulbul v4 persona overrides')
    timeout_seconds: int = Field(default=15, ge=3, le=60)
    streaming: bool = True
    max_tts_characters: int = Field(default=12000, ge=3500, le=12000)


class ContactPolicy(BaseModel):
    model_config = ConfigDict(extra='forbid')
    unsolicited_interval_hours: int = Field(default=24,strict=True,ge=1,le=168)
    max_attempts_seven_days: int = Field(default=2,strict=True,ge=1,le=10)
    refusal_cooldown_days: int = Field(default=7,strict=True,ge=1,le=90)
    rejection_cooldown_days: int = Field(default=30,strict=True,ge=1,le=365)
    pitch_limit: int = Field(default=2,strict=True,ge=1,le=3)
    allow_consented_callback_outside_window: bool = True


class MemoryPolicy(BaseModel):
    model_config = ConfigDict(extra='forbid')
    expiry_days: int = Field(default=90,strict=True,ge=1,le=365)
    proposal_minutes: int = Field(default=10,strict=True,ge=1,le=60)


class InboundPolicy(BaseModel):
    model_config = ConfigDict(extra='forbid')
    account_minutes: int = Field(default=10,strict=True,ge=1,le=60)


class AgentSettings(BaseModel):
    model_config = ConfigDict(extra='forbid')
    model: str
    timeout_seconds: int = Field(default=10, ge=3, le=60)
    cooldown_seconds: int = Field(default=60, ge=10, le=600)
    max_output_tokens: int = Field(default=1024, ge=128, le=2048)
    max_requests_per_turn: int = Field(default=4, ge=1, le=5)
    max_repair_requests_per_turn: int = Field(default=1, ge=0, le=1)
    max_tools_per_turn: int = Field(default=10, ge=1, le=16)
    max_requests_per_call: int = Field(default=80, ge=1, le=200)
    local_fallback: bool = True


class GeminiSettings(AgentSettings):
    model: str = 'gemini-3.8-flash'


class GroqSettings(AgentSettings):
    model: str = 'openai/gpt-oss-120b'


class AIRouterSettings(AgentSettings):
    model: Literal['google/gemini-3.8-flash','openai/gpt-6-luna','openai/gpt-oss-120b'] = 'google/gemini-3.8-flash'
    timeout_seconds: int = Field(default=20, ge=3, le=60)
    max_requests_per_call: int = Field(default=100, ge=1, le=200)
    local_fallback: bool = False
    reasoning_effort: Literal['low','medium','high'] | None = 'low'


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    database: str
    workbook: str
    simulation_time: datetime
    stt_provider: Literal["local", "sarvam"] = "local"
    llm_provider: Literal["local", "gemini", "groq", "airouter"] = "local"
    tts_provider: Literal["local", "sarvam"] = "local"
    tts_enabled: bool = True
    duplex: DuplexSettings = Field(default_factory=DuplexSettings)
    latency: LatencySettings = Field(default_factory=LatencySettings)
    order_review_mode: Literal['audio', 'display_or_audio'] = 'audio'
    llm_url: str = "http://127.0.0.1:8081/v1/chat/completions"
    llm_model: str = "qwen3-4b"
    gemini: GeminiSettings = Field(default_factory=GeminiSettings)
    groq: GroqSettings = Field(default_factory=GroqSettings)
    airouter: AIRouterSettings = Field(default_factory=AIRouterSettings)
    language_candidates: list[str] = Field(default_factory=lambda: ["English","Hindi","Tamil","Telugu","Marathi","Gujarati","Kannada","Malayalam","Bengali","Odia"])
    verified_languages: list[str] = Field(default_factory=list)
    language_coverage_status: str = "pending"
    features: Features = Field(default_factory=Features)
    speech: Speech = Field(default_factory=Speech)
    sarvam: SarvamSpeech = Field(default_factory=SarvamSpeech)
    contact_policy: ContactPolicy = Field(default_factory=ContactPolicy)
    memory_policy: MemoryPolicy = Field(default_factory=MemoryPolicy)
    inbound_policy: InboundPolicy = Field(default_factory=InboundPolicy)
    soft_deadline_ist: datetime

    @field_validator("simulation_time", "soft_deadline_ist")
    @classmethod
    def require_ist(cls, value: datetime) -> datetime:
        if value.utcoffset() != timedelta(hours=5, minutes=30):
            raise ValueError("Use an explicit +05:30 IST timestamp")
        return value


def load_settings(path: str | Path = "config.json") -> tuple[Settings, Path]:
    config_path = Path(path).resolve()
    from app.environment import load_environment
    load_environment(config_path.parent / '.env')
    return Settings.model_validate(json.loads(config_path.read_text(encoding="utf-8"))), config_path.parent
