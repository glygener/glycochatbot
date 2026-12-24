FROM python:3.11-slim

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    git \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# CPU-only PyTorch: the containers run without a GPU, and the default PyPI build of torch
# pulls several GB of NVIDIA CUDA libraries (images ~11 GB). Installed in its own layer
# before the requirements, so sentence-transformers reuses it and edits to requirements.txt
# do not re-download it.
RUN pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu

COPY apps/backend/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

# Tokenizer file for messages.token_count, saved in the image so it is not downloaded later.
ENV TIKTOKEN_CACHE_DIR=/app/tiktoken
RUN python -c "import tiktoken; tiktoken.get_encoding('o200k_base')"

COPY packages /app/packages
COPY apps/backend /app/apps/backend
COPY config /app/config
COPY prompts /app/prompts

WORKDIR /app/apps/backend/src
ENV PYTHONPATH=/app/packages:/app/apps/backend/src
ENV PYTHONUNBUFFERED=1
ENV HF_HOME=/app/cache/huggingface

# Not root. Compose may use another user id (APP_UID in .env), so HOME is a folder for all.
RUN useradd --uid 1000 --no-create-home app \
    && mkdir -p /app/data /app/logs /app/cache/huggingface \
    && chown -R app:app /app/data /app/logs /app/cache
ENV HOME=/tmp USER=app
USER app
