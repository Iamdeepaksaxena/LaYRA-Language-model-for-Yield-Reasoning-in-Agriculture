"""Static description of the three LaYRA training stages and where their weights live."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ModelSpec:
    key: str  # stable API identifier
    label: str
    stage: str
    description: str
    folder: str  # directory name inside the models dir
    csv_column: str  # column in the 500-question evaluation CSV
    metrics_name: str  # row name in the evaluation metrics CSV


MODEL_SPECS: tuple[ModelSpec, ...] = (
    ModelSpec(
        key="dapt",
        label="LaYRA-DAPT",
        stage="Stage 1",
        description="Learns agriculture vocabulary from 10,000 documents.",
        folder="TinyLlama-Agriculture-Non-Instruction-fine-tuned-model",
        csv_column="non_instruction",
        metrics_name="TinyLlama-DAPT",
    ),
    ModelSpec(
        key="sft",
        label="LaYRA-SFT",
        stage="Stage 2",
        description="Learns to answer questions, using 15,000 Q&A pairs.",
        folder="TinyLlama-Agriculture-Instruction-Fine-Tuned",
        csv_column="instruction",
        metrics_name="TinyLlama-SFT",
    ),
    ModelSpec(
        key="dpo",
        label="LaYRA-DPO",
        stage="Stage 3",
        description="Tuned toward preferred answers with 908 pairs. The final model.",
        folder="TinyLlama-Agriculture-Preference-Aligned",
        csv_column="preference",
        metrics_name="TinyLlama-DPO",
    ),
)

SPECS_BY_KEY = {s.key: s for s in MODEL_SPECS}


class UnknownModel(KeyError):
    """The requested model key is not one of dapt / sft / dpo."""


class ModelNotAvailable(RuntimeError):
    """The model is known but its weights are not on disk (or cannot be loaded)."""


def get_spec(key: str) -> ModelSpec:
    try:
        return SPECS_BY_KEY[key]
    except KeyError as exc:
        raise UnknownModel(key) from exc


def weights_present(models_dir: Path, spec: ModelSpec) -> bool:
    folder = models_dir / spec.folder
    return (folder / "config.json").is_file() and (folder / "model.safetensors").is_file()
