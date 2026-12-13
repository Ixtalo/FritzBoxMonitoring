# syntax=docker/dockerfile:1

# --- Stage 1: build virtual environment and wheel with Poetry ---
FROM docker.io/library/python:3.13-slim AS builder

ENV POETRY_VIRTUALENVS_IN_PROJECT=1 \
    POETRY_NO_INTERACTION=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

RUN pip install --no-cache-dir "poetry>=2.0,<3.0"

COPY pyproject.toml poetry.lock ./
RUN poetry install --only main --no-root

COPY README.md LICENSE ./
COPY fritzboxmonitoring ./fritzboxmonitoring
RUN poetry build -f wheel \
    && /app/.venv/bin/pip install --no-cache-dir --no-deps dist/*.whl

# --- Stage 2: minimal runtime image ---
FROM docker.io/library/python:3.13-slim

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    TZ=Europe/Berlin \
    HOME=/tmp \
    OUTPUT_DIR=/data \
    FB_PAGESROOTDIR=/data/7590 \
    FB_LOGFILE=/data/fritzbox_logs.gz \
    TEMP=/cache \
    STREAMLIT_SERVER_BASE_URL_PATH="" \
    STREAMLIT_BROWSER_GATHER_USAGE_STATS=false

RUN apt-get update \
    && apt-get install -y --no-install-recommends tzdata \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 1000 fbmon \
    && useradd --uid 1000 --gid fbmon --create-home --shell /usr/sbin/nologin fbmon \
    && mkdir -p /app /data /cache \
    && chown -R fbmon:fbmon /app /data /cache

WORKDIR /app

COPY --from=builder --chown=fbmon:fbmon /app/.venv /app/.venv

USER fbmon

EXPOSE 8501

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD python -c "import os, urllib.request; p = os.environ.get('STREAMLIT_SERVER_BASE_URL_PATH', '').strip('/'); url = f'http://127.0.0.1:8501/{p}/_stcore/health' if p else 'http://127.0.0.1:8501/_stcore/health'; urllib.request.urlopen(url, timeout=3)"

ENTRYPOINT ["fbmon", "web", "--address", "0.0.0.0", "--port", "8501"]
