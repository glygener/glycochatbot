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

COPY apps/ingestion/requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt

COPY packages /app/packages
COPY apps/ingestion /app/apps/ingestion
COPY config /app/config
# The corpus (PDF or converted text) is mounted at run time by docker-compose.ingest.yml;
# it is not baked into the image (data/ and *.pdf are not in git).
RUN mkdir -p /app/data/converted /app/data/corpus

WORKDIR /app/apps/ingestion/src
ENV PYTHONPATH=/app/packages:/app/apps/ingestion/src
ENV PYTHONUNBUFFERED=1
ENV HF_HOME=/root/.cache/huggingface
