"""HTTP routes. Thin layer: validate -> call engine -> shape the response."""
from __future__ import annotations

import json
import logging
import time
from typing import Iterator

from fastapi import APIRouter, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

from . import evaluation
from .engine import Engine, GenParams
from .guard import REFUSAL, is_agriculture
from .prompts import build_prompt
from .registry import MODEL_SPECS, ModelNotAvailable, UnknownModel, get_spec
from .schemas import (
    CompareRequest, CompareResponse, GenerateRequest, GenerateResponse, GenerationParams,
    HealthResponse, ModelInfo,
)

log = logging.getLogger("layra.api")
router = APIRouter(prefix="/api")
_STARTED = time.monotonic()


def _engine(request: Request) -> Engine:
    return request.app.state.engine


def _off_topic(request: Request, text: str) -> bool:
    """True when the topic guard is on and the text is not about agriculture."""
    return request.app.state.settings.topic_guard and not is_agriculture(text)


def _params(p: GenerationParams) -> GenParams:
    return GenParams(p.max_new_tokens, p.temperature, p.top_p, p.repetition_penalty)


def _generate_one(engine: Engine, key: str, question: str, template: str, params: GenParams) -> GenerateResponse:
    spec = get_spec(key)  # raises UnknownModel
    result = engine.generate(key, build_prompt(question, template), params)
    return GenerateResponse(
        model=key, label=spec.label, answer=result.text, prompt_tokens=result.prompt_tokens,
        new_tokens=result.new_tokens, latency_ms=result.latency_ms,
        tokens_per_second=result.tokens_per_second,
    )


@router.get("/health", response_model=HealthResponse, tags=["system"])
async def health(request: Request) -> HealthResponse:
    engine = _engine(request)
    return HealthResponse(
        engine=engine.name, engine_note=engine.note, device=engine.device,
        loaded_models=engine.loaded_keys(), uptime_seconds=round(time.monotonic() - _STARTED, 1),
    )


@router.get("/models", response_model=list[ModelInfo], tags=["models"])
async def list_models(request: Request) -> list[ModelInfo]:
    engine = _engine(request)
    loaded = set(engine.loaded_keys())
    return [
        ModelInfo(key=s.key, label=s.label, stage=s.stage, description=s.description,
                  available=engine.is_available(s.key), loaded=s.key in loaded)
        for s in MODEL_SPECS
    ]


@router.post("/generate", response_model=GenerateResponse, tags=["inference"])
async def generate(body: GenerateRequest, request: Request) -> GenerateResponse:
    engine = _engine(request)
    spec = get_spec(body.model)
    if _off_topic(request, body.question):
        return GenerateResponse(model=body.model, label=spec.label, answer=REFUSAL, off_topic=True)
    return await run_in_threadpool(
        _generate_one, engine, body.model, body.question, body.template, _params(body))


@router.post("/generate/stream", tags=["inference"])
async def generate_stream(body: GenerateRequest, request: Request) -> StreamingResponse:
    """Server-Sent Events: ``{"token": ...}`` deltas, then ``{"done": true, ...stats}``."""
    engine = _engine(request)
    get_spec(body.model)  # fail fast with a 404 before the stream starts
    prompt = build_prompt(body.question, body.template)
    params = _params(body)
    declined = _off_topic(request, body.question)

    def events() -> Iterator[str]:
        if declined:  # never reaches the model
            yield f"data: {json.dumps({'token': REFUSAL})}\n\n"
            yield "data: " + json.dumps({"done": True, "off_topic": True, "prompt_tokens": 0, "new_tokens": 0,
                                         "latency_ms": 0, "tokens_per_second": 0}) + "\n\n"
            return
        try:
            for ev in engine.stream(body.model, prompt, params):
                if ev.token is not None:
                    yield f"data: {json.dumps({'token': ev.token})}\n\n"
                elif ev.generation is not None:
                    g = ev.generation
                    yield "data: " + json.dumps({
                        "done": True, "prompt_tokens": g.prompt_tokens, "new_tokens": g.new_tokens,
                        "latency_ms": g.latency_ms, "tokens_per_second": g.tokens_per_second,
                    }) + "\n\n"
        except ModelNotAvailable as exc:
            yield f"data: {json.dumps({'error': str(exc)})}\n\n"
        except Exception:  # noqa: BLE001 - never leak internals to the client
            log.exception("stream failed")
            yield f"data: {json.dumps({'error': 'Generation failed. See server logs.'})}\n\n"

    return StreamingResponse(
        events(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/compare", response_model=CompareResponse, tags=["inference"])
async def compare(body: CompareRequest, request: Request) -> CompareResponse:
    """Run the same question through several stages. One failing model does not fail the rest."""
    engine = _engine(request)
    for key in body.models:
        get_spec(key)  # 404 on unknown key before doing any work
    if _off_topic(request, body.question):
        return CompareResponse(question=body.question, engine=engine.name, results=[],
                               off_topic=True, message=REFUSAL)
    params = _params(body)

    def run() -> list[GenerateResponse]:
        out = []
        for key in body.models:
            try:
                out.append(_generate_one(engine, key, body.question, body.template, params))
            except ModelNotAvailable as exc:
                out.append(GenerateResponse(model=key, label=get_spec(key).label, error=str(exc)))
        return out

    return CompareResponse(question=body.question, engine=engine.name, results=await run_in_threadpool(run))


@router.get("/metrics", tags=["evaluation"])
async def metrics(request: Request) -> dict:
    """BERTScore / ROUGE per stage, read from the project's metrics/ CSV."""
    return {"models": evaluation.load_metrics(request.app.state.settings.metrics_dir)}


@router.get("/samples", tags=["evaluation"])
async def samples(request: Request, n: int = Query(1, ge=1, le=10)) -> dict:
    """Random questions from the 500-question evaluation set, with recorded answers."""
    return {"samples": evaluation.random_samples(request.app.state.settings.metrics_dir, n)}
