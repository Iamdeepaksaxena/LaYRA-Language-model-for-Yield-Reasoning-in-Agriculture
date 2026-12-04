"""Runtime configuration, read once from environment variables (12-factor style)."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer, got {raw!r}") from exc


@dataclass(frozen=True)
class Settings:
    models_dir: Path = REPO_ROOT / "models"
    metrics_dir: Path = REPO_ROOT / "metrics"
    frontend_dir: Path = REPO_ROOT / "app" / "frontend"
    # "transformers" = your real models (default). "mock" = canned text, only if explicitly requested.
    engine: str = "transformers"
    device: str = "auto"  # auto | cpu | cuda
    max_loaded_models: int = 1  # LRU size; each model is ~2.2 GB in fp16
    rate_limit_per_minute: int = 30
    topic_guard: bool = True  # refuse questions that are not about agriculture
    log_level: str = "INFO"

    @classmethod
    def from_env(cls) -> "Settings":
        d = cls()
        engine = os.getenv("LAYRA_ENGINE", d.engine).lower()
        if engine not in {"transformers", "mock"}:
            raise ValueError("LAYRA_ENGINE must be transformers or mock")
        device = os.getenv("LAYRA_DEVICE", d.device).lower()
        if device not in {"auto", "cpu", "cuda"}:
            raise ValueError("LAYRA_DEVICE must be auto, cpu or cuda")
        return cls(
            models_dir=Path(os.getenv("LAYRA_MODELS_DIR", d.models_dir)),
            metrics_dir=Path(os.getenv("LAYRA_METRICS_DIR", d.metrics_dir)),
            frontend_dir=d.frontend_dir,
            engine=engine,
            device=device,
            max_loaded_models=max(1, _env_int("LAYRA_MAX_LOADED_MODELS", d.max_loaded_models)),
            rate_limit_per_minute=_env_int("LAYRA_RATE_LIMIT_PER_MINUTE", d.rate_limit_per_minute),
            topic_guard=os.getenv("LAYRA_TOPIC_GUARD", "1").strip().lower() not in {"0", "false", "no", "off"},
            log_level=os.getenv("LAYRA_LOG_LEVEL", d.log_level).upper(),
        )
