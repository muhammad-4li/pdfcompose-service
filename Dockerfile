# syntax=docker/dockerfile:1
#
# Targets:
#   runtime (default)  normalize, merge, rasterize, compose, signing. Small.
#   ml                 runtime + form-field detection (CPU-only PyTorch). Several GB.
#
# Where the library comes from is a build argument, so the image is built from a
# released version and not from whatever is on a developer's machine. The
# default is the release tag on GitHub; override it to use another version:
#   docker build --build-arg PDFCOMPOSE_SPEC="pdfcompose[sign] @ git+https://github.com/muhammad-4li/pdfcompose@main" .

FROM python:3.11-slim AS builder
ARG PDFCOMPOSE_SPEC="pdfcompose[sign] @ git+https://github.com/muhammad-4li/pdfcompose@v0.1.0"
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
WORKDIR /build
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
# Wheels for the service and everything it needs, built where git is available.
RUN --mount=type=cache,target=/root/.cache/pip \
    pip wheel --wheel-dir /wheels "${PDFCOMPOSE_SPEC}" .

FROM python:3.11-slim AS runtime
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
RUN useradd --system --create-home --uid 10001 app
# The wheels are mounted for this one step instead of copied, so they add nothing to the image.
# --no-index: install only what was built above, nothing newer from the network.
RUN --mount=type=bind,from=builder,source=/wheels,target=/wheels \
    pip install --no-index --find-links /wheels pdfcompose-service
USER app
WORKDIR /home/app
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2).status == 200 else 1)"
# One process: compose work runs in a thread pool inside it (COMPOSE_WORKERS).
# Scale by running more containers.
CMD ["uvicorn", "pdfcompose_service.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]

FROM runtime AS ml
USER root
# libglib/libgl are needed by OpenCV, which the detection stack imports.
RUN apt-get update && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*
# Plain `pip install torch` on Linux pulls the CUDA build and several GB of GPU
# libraries. This container has no GPU, so install the CPU build first; the
# detect extra's own torch requirement is then already satisfied.
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --timeout=100 --retries=10 --index-url https://download.pytorch.org/whl/cpu torch torchvision
# pdfcompose is already installed, so this adds only the extra's dependencies.
RUN --mount=type=cache,target=/root/.cache/pip \
    pip install --timeout=100 --retries=10 "pdfcompose[detect]>=0.1.0,<0.2"
USER app
ENV OMP_NUM_THREADS=2 HF_HOME=/home/app/.cache/huggingface
# Bake the model weights in so containers need no network at start. Best effort:
# if it fails, /detect downloads them on first use.
RUN python -c "from pdfcompose.detect.detector import load_model; load_model()" || true
