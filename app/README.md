# LaYRA Web App

A chat interface and Python API that serve the three LaYRA training stages
(**DAPT → SFT → DPO**, TinyLlama-1.1B) built in the notebooks of this repository. Ask agriculture
questions, compare how each stage answers, and browse the evaluation scores.

<p align="center">
  <img src="../assets/ui_chat_answer.png" width="92%" alt="Chat answering a question about drip irrigation">
</p>

## What it does

| Page | Purpose |
|---|---|
| **Chat** | Ask a question and watch the answer stream in token by token. Pick DAPT, SFT or DPO in the sidebar. Six starter questions are provided, each one checked to give a good answer on the final model. |
| **Compare stages** | The same question through all three stages with greedy decoding, so any difference comes from training. |
| **Evaluation** | BERTScore and ROUGE for each stage, read from `metrics/`. |
| **About** | How the three stages were trained. |

<p align="center">
  <img src="../assets/ui_compare.png" width="92%" alt="Compare page showing the three stages answering the same question">
</p>

<table>
  <tr>
    <td><img src="../assets/ui_chat_off_topic.png" alt="Polite refusal of an off-topic question"></td>
    <td><img src="../assets/ui_evaluation.png" alt="Evaluation scores"></td>
  </tr>
  <tr>
    <td align="center">Off-topic questions are declined</td>
    <td align="center">Evaluation scores</td>
  </tr>
</table>

## Run it

From the **repository root**:

```bash
python -m venv .venv && source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r app/requirements.txt
uvicorn app.backend.main:app --port 8765
```

Open <http://localhost:8765>. Use any free port; port 8000 is often already taken.

The server serves **your real models only**. It expects the three merged models exported from notebook 03,
unzipped into `models/` (this folder is git-ignored because the weights are about 6 GB):

```
models/
├── TinyLlama-Agriculture-Non-Instruction-fine-tuned-model/   -> "dapt"
├── TinyLlama-Agriculture-Instruction-Fine-Tuned/             -> "sft"
└── TinyLlama-Agriculture-Preference-Aligned/                 -> "dpo"  (all three stages)
```

If `torch`/`transformers` or the weights are missing, the server refuses to start with a clear error.
It never substitutes canned text. A mock engine exists for UI development only, and is used only when you
set `LAYRA_ENGINE=mock` (the UI then shows an amber banner).

Configuration is by environment variables; see `.env.example`.

## Topic guard

LaYRA only answers agriculture questions. Anything else gets a polite refusal in about 0.2 seconds, without
calling the model:

> I'm here for agriculture only: crops, soil, fertilizers, pests, diseases, irrigation and everything about
> farming. Please ask me something in that area and I'll be glad to help.

The guard is a keyword filter in `backend/guard.py`, not a semantic classifier. On the 500 evaluation questions
it wrongly refuses about 5.6%, mostly ambiguous ones such as "What is CAN?". A question that includes a farming
word will pass, and an unusual farming question without any listed word will be declined. Extend the word lists
to tune it, or set `LAYRA_TOPIC_GUARD=0` to turn it off.

## API

| Method & path | Purpose |
|---|---|
| `GET /api/health` | Engine, device, loaded models, uptime |
| `GET /api/models` | The three stages, whether weights exist, whether loaded |
| `POST /api/generate` | One answer from one model, with latency and tokens per second |
| `POST /api/generate/stream` | Same, streamed as Server-Sent Events |
| `POST /api/compare` | The same question through several stages; one failure doesn't fail the rest |
| `GET /api/metrics` | BERTScore and ROUGE per stage, read from `metrics/*.csv` |
| `GET /api/samples` | Random questions from the 500-question evaluation set |

```bash
curl -s localhost:8765/api/compare -H 'content-type: application/json' \
     -d '{"question":"What is mulching and what are its benefits?"}'
```

Errors: `404` unknown model, `422` invalid input, `429` rate limited (with `Retry-After`),
`503` weights missing or failed to load.

## Design decisions

- **Engine interface.** `engine.py` defines a small `Engine` protocol with a real implementation
  (`TransformersEngine`) and a deterministic `MockEngine`. The API layer never imports torch.
- **Lazy loading and an LRU cache.** Models load on first use and the cache keeps `LAYRA_MAX_LOADED_MODELS`
  of them (default 1), because each is 2.2 GB in fp16 and about 4.4 GB in fp32 on CPU. A lock serialises
  generation: concurrent forward passes on one small device add latency and out-of-memory risk, not throughput.
- **Prompt format matches training.** The default template is the SFT format
  (`### Input:\n…\n### Response:\n`). The `raw` template is what the 500-question evaluation used.
- **Streaming.** `TextIteratorStreamer` runs in a worker thread. A stopping criterion cancels generation if the
  client disconnects, so abandoned requests don't keep the model busy.
- **Failure isolation.** `/compare` reports per-model errors instead of failing the whole call. Internal
  exceptions are logged server-side and never leaked to clients.
- **Operational basics.** Request IDs (`X-Request-ID`), timing headers, access logs, per-IP rate limiting,
  input bounds on every field, and configuration only from the environment.
- **Frontend safety.** Model output is untrusted, so the UI only uses `textContent`, never `innerHTML`. The
  interface is plain HTML, CSS and JavaScript with no build step.

## Project layout

```
app/
├── backend/
│   ├── main.py         application factory
│   ├── api.py          routes
│   ├── engine.py       real and mock inference engines
│   ├── guard.py        agriculture topic filter
│   ├── registry.py     the three stages and where their weights live
│   ├── schemas.py      request and response models
│   ├── prompts.py      prompt templates
│   ├── evaluation.py   reads the metrics and evaluation CSVs
│   ├── middleware.py   request IDs, access log, rate limit
│   └── config.py       environment-based settings
├── frontend/           index.html, styles.css, app.js, favicon.svg
├── Dockerfile
├── requirements.txt
└── .env.example
```

## Known limits

- **Speed.** On a CPU, expect roughly 1–2 tokens per second: a first answer takes about a minute (model load)
  and later answers 20–60 seconds. Compare runs the three models one after another, so it takes several
  minutes. A GPU makes this much faster.
- **Model quality.** A 1.1B model can be fluent and wrong. In testing it answered some questions well
  (crop rotation, soil pH, mulching, drip irrigation) and others badly, including some disease questions.
  It is not agronomic advice.
- **Single process.** The rate limiter and model cache are per-process. For several workers or replicas, move
  the limiter to Redis and run one model per worker.
- **Base model mismatch in the notebooks.** The notebooks merged the adapters into `TinyLlama-1.1B-Chat-v1.0`,
  not the intermediate-step base used for training. That is in the notebooks, not this app, but it may affect
  output quality.
- **Docker.** A `Dockerfile` is included but has not been built or tested.
