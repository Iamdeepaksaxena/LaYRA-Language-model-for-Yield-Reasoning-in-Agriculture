# Build from the repository root:  docker build -f app/Dockerfile -t layra .
# Run (weights are mounted, not baked in):
#   docker run -p 8000:8000 -v "$PWD/models:/srv/models:ro" layra
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 LAYRA_MODELS_DIR=/srv/models LAYRA_METRICS_DIR=/srv/metrics

WORKDIR /srv
COPY app/requirements.txt app/requirements.txt
# CPU-only torch keeps the image ~1.5 GB smaller than the default CUDA wheel.
RUN pip install --index-url https://download.pytorch.org/whl/cpu torch \
 && pip install -r app/requirements.txt

COPY app app
COPY metrics metrics

RUN useradd -m layra
USER layra
EXPOSE 8000
CMD ["uvicorn", "app.backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
