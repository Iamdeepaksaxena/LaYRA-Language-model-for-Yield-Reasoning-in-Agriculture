"""Read-only access to the project's existing evaluation artifacts in ./metrics."""
from __future__ import annotations

import csv
import random
from functools import lru_cache
from pathlib import Path

from .registry import MODEL_SPECS

METRICS_FILE = "Agriculture_DAPT_SFT_DPO_Evaluation_Metrics.csv"
SAMPLES_FILE = "agriculture_llm_evaluation_and_response_generation_sample_500.csv"
_SCORE_COLUMNS = {"BERTScore": "bertscore", "ROUGE-1": "rouge1", "ROUGE-2": "rouge2", "ROUGE-L": "rougeL"}


@lru_cache(maxsize=8)
def _read_csv(path: str, mtime: float) -> tuple[dict, ...]:  # mtime busts the cache on change
    with open(path, newline="", encoding="utf-8") as fh:
        return tuple(csv.DictReader(fh))


def _rows(path: Path) -> tuple[dict, ...]:
    if not path.is_file():
        return ()
    return _read_csv(str(path), path.stat().st_mtime)


def load_metrics(metrics_dir: Path) -> list[dict]:
    """One entry per model with BERTScore / ROUGE scores, in training order."""
    by_name = {r["Model"]: r for r in _rows(metrics_dir / METRICS_FILE)}
    out = []
    for spec in MODEL_SPECS:
        row = by_name.get(spec.metrics_name)
        if row is None:
            continue
        scores = {api: round(float(row[col]), 4) for col, api in _SCORE_COLUMNS.items() if col in row}
        out.append({"model": spec.key, "label": spec.label, "scores": scores})
    return out


def random_samples(metrics_dir: Path, n: int = 1, rng: random.Random | None = None) -> list[dict]:
    """Random evaluation questions with the reference answer and each model's recorded answer."""
    rows = _rows(metrics_dir / SAMPLES_FILE)
    if not rows:
        return []
    rng = rng or random
    picked = rng.sample(range(len(rows)), k=min(n, len(rows)))
    return [
        {
            "question": rows[i]["question"],
            "reference": rows[i]["reference"],
            "recorded_answers": {s.key: (rows[i].get(s.csv_column) or "") for s in MODEL_SPECS},
        }
        for i in picked
    ]
