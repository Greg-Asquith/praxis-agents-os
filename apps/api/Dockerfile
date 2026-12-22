# apps/api/Dockerfile

# --- Builder: install locked uv deps with build tools, then discard tools ---
FROM python:3.12.16-slim-trixie AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv

COPY --from=ghcr.io/astral-sh/uv:0.11.7 /uv /uvx /bin/

WORKDIR /app

# Install only what's needed to build any native wheels
RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential gcc \
    && rm -rf /var/lib/apt/lists/*

ENV PATH="/opt/venv/bin:$PATH"

# Install Python deps first to maximize layer cache.
ARG CLOUD_EXTRA=""
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev ${CLOUD_EXTRA:+--extra ${CLOUD_EXTRA}}

# --- Runtime: minimal image + non-root user ---
FROM python:3.12.16-slim-trixie AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080 \
    PATH="/opt/venv/bin:$PATH"

WORKDIR /app

# Create an unprivileged user first so we can copy with ownership
RUN useradd --create-home --uid 1001 appuser

# The base image ships the standard library without bytecode, and the
# non-root runtime can't cache it, so compile it once here for cold starts.
RUN python -m compileall -q -j 0 /usr/local/lib/python3.12

# Copy only the virtualenv and app code with correct ownership
COPY --from=builder --chown=1001:1001 /opt/venv /opt/venv
COPY --chown=1001:1001 . .
# Build app bytecode here rather than shipping whatever the build machine had.
RUN python -m compileall -q -j 0 /app

USER 1001:1001

EXPOSE 8080

# --- Local Development ---
FROM runtime AS dev

ENV WATCHFILES_FORCE_POLLING=true

CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT:-8080} --reload --reload-dir /app --no-access-log"]

# --- Production ---
FROM runtime AS production

HEALTHCHECK --interval=30s --timeout=10s --start-period=30s --retries=3 \
  CMD python -c "import os, urllib.request; urllib.request.urlopen(f\"http://localhost:{os.getenv('PORT', '8080')}/healthz\", timeout=5)"

# Respect Cloud Run's PORT and bind to all interfaces. Open connections get 2 seconds at shutdown,
# so running jobs return to the queue inside Cloud Run's 10.
CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port ${PORT:-8080} --no-access-log --timeout-graceful-shutdown 2"]
