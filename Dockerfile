FROM python:3.13-slim AS builder

WORKDIR /build
COPY pyproject.toml README.md ./
COPY src ./src
RUN python -m venv /venv \
    && /venv/bin/pip install --no-cache-dir --upgrade pip \
    && /venv/bin/pip install --no-cache-dir .

FROM python:3.13-slim

RUN groupadd --gid 10001 apm \
    && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin apm \
    && install -d -o apm -g apm -m 0700 /config \
    && install -d -o apm -g apm -m 0750 /music
COPY --from=builder /venv /venv

ENV PATH="/venv/bin:$PATH" \
    APM_DATA_DIR=/config \
    APM_HOST=0.0.0.0 \
    APM_PORT=8000 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

USER apm
EXPOSE 8000
VOLUME ["/config", "/music"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3)"]
CMD ["artist-photo-manager"]

