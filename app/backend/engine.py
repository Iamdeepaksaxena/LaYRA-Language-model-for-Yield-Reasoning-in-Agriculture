"""Inference engines behind one small interface.

* ``TransformersEngine`` - real models via Hugging Face Transformers. torch/transformers
  are imported lazily so the API (and its tests) run without them installed.
* ``MockEngine`` - deterministic stand-in used for tests and UI demos without weights.

Both implement the ``Engine`` protocol, so the API layer never knows which one it has.
"""
from __future__ import annotations

import logging
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, Protocol

from .config import Settings
from .registry import MODEL_SPECS, ModelNotAvailable, get_spec, weights_present

log = logging.getLogger("layra.engine")


@dataclass(frozen=True)
class GenParams:
    max_new_tokens: int = 128
    temperature: float = 0.0
    top_p: float = 0.9
    repetition_penalty: float = 1.1


@dataclass
class Generation:
    text: str
    prompt_tokens: int
    new_tokens: int
    latency_ms: float

    @property
    def tokens_per_second(self) -> float:
        return round(self.new_tokens / (self.latency_ms / 1000), 2) if self.latency_ms > 0 else 0.0


@dataclass
class StreamEvent:
    """Either a text delta (``token``) or the final stats (``generation`` with empty text)."""

    token: str | None = None
    generation: Generation | None = None


class Engine(Protocol):
    name: str
    device: str
    note: str

    def is_available(self, key: str) -> bool: ...
    def loaded_keys(self) -> list[str]: ...
    def generate(self, key: str, prompt: str, params: GenParams) -> Generation: ...
    def stream(self, key: str, prompt: str, params: GenParams) -> Iterator[StreamEvent]: ...


# --------------------------------------------------------------------------- real


class TransformersEngine:
    name = "transformers"

    def __init__(self, settings: Settings):
        import torch  # noqa: WPS433 - deliberate lazy import

        self._torch = torch
        self._settings = settings
        self.device = self._pick_device(settings.device)
        self.note = f"Real models from {settings.models_dir}"
        self._cache: OrderedDict[str, tuple] = OrderedDict()  # key -> (model, tokenizer)
        # One lock serialises model loading and generation: a 1.1B model on a single
        # CPU/GPU gains nothing from concurrent forward passes and risks OOM.
        self._lock = threading.RLock()

    def _pick_device(self, wanted: str) -> str:
        if wanted == "auto":
            return "cuda" if self._torch.cuda.is_available() else "cpu"
        if wanted == "cuda" and not self._torch.cuda.is_available():
            raise RuntimeError("LAYRA_DEVICE=cuda but CUDA is not available")
        return wanted

    def is_available(self, key: str) -> bool:
        return weights_present(self._settings.models_dir, get_spec(key))

    def loaded_keys(self) -> list[str]:
        with self._lock:
            return list(self._cache)

    def _load(self, key: str):
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
                return self._cache[key]
            spec = get_spec(key)
            if not weights_present(self._settings.models_dir, spec):
                raise ModelNotAvailable(
                    f"Weights for '{key}' not found in {self._settings.models_dir / spec.folder}"
                )
            from transformers import AutoModelForCausalLM, AutoTokenizer

            path: Path = self._settings.models_dir / spec.folder
            started = time.perf_counter()
            dtype = self._torch.float16 if self.device == "cuda" else self._torch.float32
            try:
                tokenizer = AutoTokenizer.from_pretrained(path)
                model = AutoModelForCausalLM.from_pretrained(path, dtype=dtype)
            except Exception as exc:  # corrupt files, OOM, version mismatch...
                raise ModelNotAvailable(f"Could not load '{key}': {exc}") from exc
            model.to(self.device).eval()
            self._cache[key] = (model, tokenizer)
            log.info("loaded %s on %s in %.1fs", key, self.device, time.perf_counter() - started)
            while len(self._cache) > self._settings.max_loaded_models:
                evicted, _ = self._cache.popitem(last=False)
                log.info("evicted %s (LRU)", evicted)
            if self.device == "cuda":
                self._torch.cuda.empty_cache()
            return self._cache[key]

    def _gen_kwargs(self, tokenizer, params: GenParams) -> dict:
        kwargs = dict(
            max_new_tokens=params.max_new_tokens,
            repetition_penalty=params.repetition_penalty,
            pad_token_id=tokenizer.eos_token_id,
            eos_token_id=tokenizer.eos_token_id,
        )
        if params.temperature > 0:
            kwargs.update(do_sample=True, temperature=params.temperature, top_p=params.top_p)
        else:
            kwargs.update(do_sample=False)  # greedy, same as the 500-question evaluation
        return kwargs

    def generate(self, key: str, prompt: str, params: GenParams) -> Generation:
        with self._lock:
            model, tokenizer = self._load(key)
            inputs = tokenizer(prompt, return_tensors="pt").to(self.device)
            started = time.perf_counter()
            with self._torch.inference_mode():
                out = model.generate(**inputs, **self._gen_kwargs(tokenizer, params))
            prompt_len = inputs["input_ids"].shape[1]
            new_ids = out[0, prompt_len:]
            text = tokenizer.decode(new_ids, skip_special_tokens=True).strip()
            return Generation(text, prompt_len, int(new_ids.shape[0]),
                              round((time.perf_counter() - started) * 1000, 1))

    def stream(self, key: str, prompt: str, params: GenParams) -> Iterator[StreamEvent]:
        from transformers import StoppingCriteria, StoppingCriteriaList, TextIteratorStreamer

        torch = self._torch
        cancel = threading.Event()

        class _Cancel(StoppingCriteria):
            def __call__(self, input_ids, scores, **kwargs):  # noqa: ANN001
                return torch.full((input_ids.shape[0],), cancel.is_set(), dtype=torch.bool,
                                  device=input_ids.device)

        # Load in the caller's thread so load errors surface as normal exceptions.
        with self._lock:
            model, tokenizer = self._load(key)
        inputs = tokenizer(prompt, return_tensors="pt").to(self.device)
        prompt_len = inputs["input_ids"].shape[1]
        streamer = TextIteratorStreamer(tokenizer, skip_prompt=True, skip_special_tokens=True)
        box: dict = {}

        def _run() -> None:
            try:
                with self._lock, torch.inference_mode():
                    out = model.generate(
                        **inputs, streamer=streamer,
                        stopping_criteria=StoppingCriteriaList([_Cancel()]),
                        **self._gen_kwargs(tokenizer, params),
                    )
                box["new_tokens"] = int(out.shape[1] - prompt_len)
            except Exception as exc:  # noqa: BLE001 - reported to the consumer below
                box["error"] = exc
                streamer.end()

        started = time.perf_counter()
        worker = threading.Thread(target=_run, daemon=True)
        worker.start()
        text = ""
        try:
            for delta in streamer:
                text += delta
                yield StreamEvent(token=delta)
        finally:
            cancel.set()  # client went away -> stop generating
            worker.join(timeout=30)
        if "error" in box:
            raise box["error"]
        yield StreamEvent(generation=Generation(
            text.strip(), prompt_len, box.get("new_tokens", 0),
            round((time.perf_counter() - started) * 1000, 1)))


# --------------------------------------------------------------------------- mock

_CANNED = {
    "dapt": "Agricultural practice varies by region, soil type and crop. Farmers should consider climate, "
            "soil fertility and local conditions when planning production.",
    "sft": "A common approach is to monitor the crop regularly, apply the recommended inputs at the right "
           "growth stage and keep the field free of weeds and pests.",
    "dpo": "Good management combines timely sowing, balanced fertilisation, proper irrigation and "
           "integrated pest control. Consult your local extension service for variety-specific advice.",
}


class MockEngine:
    """Deterministic fake model. Clearly labelled as such in /api/health and the UI."""

    name = "mock"
    device = "none"
    note = "Mock engine: canned text, no real model is running. Put weights in ./models for real output."

    def __init__(self, delay: float = 0.0):
        self._delay = delay
        self._used: list[str] = []

    def is_available(self, key: str) -> bool:
        get_spec(key)
        return True

    def loaded_keys(self) -> list[str]:
        return list(self._used)

    def _touch(self, key: str) -> None:
        get_spec(key)
        if key not in self._used:
            self._used.append(key)

    def generate(self, key: str, prompt: str, params: GenParams) -> Generation:
        self._touch(key)
        time.sleep(self._delay)
        words = _CANNED[key].split()[: params.max_new_tokens]
        return Generation(" ".join(words), len(prompt.split()), len(words), max(self._delay * 1000, 1.0))

    def stream(self, key: str, prompt: str, params: GenParams) -> Iterator[StreamEvent]:
        gen = self.generate(key, prompt, params)
        for i, word in enumerate(gen.text.split()):
            yield StreamEvent(token=word if i == 0 else " " + word)
        yield StreamEvent(generation=gen)


# --------------------------------------------------------------------------- factory


def build_engine(settings: Settings) -> Engine:
    """Real models by default. The mock engine is used only when LAYRA_ENGINE=mock is set explicitly.

    There is deliberately no silent fallback: if torch/transformers or the weights are missing the
    server fails to start with a clear message instead of serving canned text as if it were the model.
    """
    if settings.engine == "mock":
        return MockEngine(delay=0.15)
    try:
        import torch  # noqa: F401
        import transformers  # noqa: F401
    except ImportError as exc:
        raise RuntimeError(
            "torch and transformers are required to serve the real models: pip install -r app/requirements.txt"
        ) from exc
    if not any(weights_present(settings.models_dir, s) for s in MODEL_SPECS):
        raise RuntimeError(f"No model weights found in {settings.models_dir}. Unzip the three models there.")
    return TransformersEngine(settings)
