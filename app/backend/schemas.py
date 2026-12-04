"""Request / response models. Pydantic validates and documents the whole API surface."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator


def _clean(value: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError("must not be blank")
    return value


class GenerationParams(BaseModel):
    max_new_tokens: int = Field(128, ge=1, le=512)
    temperature: float = Field(0.0, ge=0.0, le=2.0, description="0 = greedy decoding")
    top_p: float = Field(0.9, gt=0.0, le=1.0)
    repetition_penalty: float = Field(1.1, ge=1.0, le=2.0)


class GenerateRequest(GenerationParams):
    model: str = "dpo"
    question: str = Field(..., max_length=2000)
    template: Literal["instruction", "raw"] = "instruction"

    _strip = field_validator("question")(_clean)


class CompareRequest(GenerationParams):
    question: str = Field(..., max_length=2000)
    models: list[str] = Field(default_factory=lambda: ["dapt", "sft", "dpo"], min_length=1, max_length=3)
    template: Literal["instruction", "raw"] = "instruction"

    _strip = field_validator("question")(_clean)

    @field_validator("models")
    @classmethod
    def _unique(cls, v: list[str]) -> list[str]:
        if len(set(v)) != len(v):
            raise ValueError("models must be unique")
        return v


class GenerateResponse(BaseModel):
    model: str
    label: str
    answer: str = ""
    prompt_tokens: int = 0
    new_tokens: int = 0
    latency_ms: float = 0.0
    tokens_per_second: float = 0.0
    error: str | None = None
    off_topic: bool = False  # True when the question was declined as not being about agriculture


class CompareResponse(BaseModel):
    question: str
    engine: str
    results: list[GenerateResponse]
    off_topic: bool = False
    message: str | None = None


class ModelInfo(BaseModel):
    key: str
    label: str
    stage: str
    description: str
    available: bool
    loaded: bool


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    engine: str
    engine_note: str
    device: str
    loaded_models: list[str]
    uptime_seconds: float
