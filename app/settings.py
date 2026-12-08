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


class Speech(BaseModel):
    model_config = ConfigDict(extra='forbid')
    cpu_threads: int = Field(default=4, strict=True, ge=1, le=16)
    beam_size: int = Field(default=3, strict=True, ge=1, le=5)
    hindi_voice: Literal['hf_alpha','hf_beta','hm_omega','hm_psi'] = 'hf_alpha'


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    database: str
    workbook: str
    simulation_time: datetime
    stt_provider: Literal["local"] = "local"
    llm_provider: Literal["local"] = "local"
    tts_provider: Literal["local"] = "local"
    llm_url: str = "http://127.0.0.1:8081/v1/chat/completions"
    llm_model: str = "qwen3-4b"
    language_candidates: list[str] = Field(default_factory=lambda: ["English", "Hindi"])
    verified_languages: list[str] = Field(default_factory=list)
    language_coverage_status: str = "pending"
    features: Features = Field(default_factory=Features)
    speech: Speech = Field(default_factory=Speech)
    soft_deadline_ist: datetime

    @field_validator("simulation_time", "soft_deadline_ist")
    @classmethod
    def require_ist(cls, value: datetime) -> datetime:
        if value.utcoffset() != timedelta(hours=5, minutes=30):
            raise ValueError("Use an explicit +05:30 IST timestamp")
        return value


def load_settings(path: str | Path = "config.json") -> tuple[Settings, Path]:
    config_path = Path(path).resolve()
    return Settings.model_validate(json.loads(config_path.read_text(encoding="utf-8"))), config_path.parent
