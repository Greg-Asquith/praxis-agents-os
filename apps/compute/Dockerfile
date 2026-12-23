# apps/compute/Dockerfile
# The driver and the API's worker code come from named build contexts:
# docker build --build-context driver=apps/isolation-driver --build-context api=apps/api \
#   -f apps/compute/Dockerfile apps/compute

# --- Builder: the API's locked worker dependencies in /opt/venv ---
FROM python:3.12.16-slim-trixie AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv

COPY --from=ghcr.io/astral-sh/uv:0.14.0 /uv /bin/

WORKDIR /build
COPY --from=api pyproject.toml uv.lock ./
RUN uv sync --locked --only-group isolated-workers

# --- Runtime: driver, venv, and worker code; non-root, read-only code, no application secrets ---
FROM python:3.12.16-slim-trixie AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080 \
    PATH="/opt/venv/bin:$PATH"

RUN useradd --create-home --uid 1001 renderer

# Every request starts a Python child, and the base image ships its library without bytecode.
RUN python -m compileall -q -j 0 /usr/local/lib/python3.12

COPY --from=builder /opt/venv /opt/venv
WORKDIR /app
COPY --from=driver driver ./driver
# Exactly the files the worker processes import; the API's contract tests compare the two.
COPY --from=api \
    core/exceptions/_problem.py \
    core/exceptions/general.py \
    ./api/core/exceptions/
COPY --from=api \
    services/datasets/__init__.py \
    services/datasets/rows.py \
    services/datasets/worker_process.py \
    ./api/services/datasets/
COPY --from=api \
    services/documents/__init__.py \
    services/documents/docx_edit.py \
    services/documents/docx_model.py \
    services/documents/editing.py \
    services/documents/handlers.py \
    services/documents/markdown.py \
    services/documents/packages.py \
    services/documents/pptx_edit.py \
    services/documents/pptx_model.py \
    services/documents/precheck.py \
    services/documents/reading.py \
    services/documents/tables.py \
    services/documents/web_inspect.py \
    services/documents/web_page.py \
    services/documents/web_tags.py \
    services/documents/worker_process.py \
    services/documents/xlsx_custom_xml.py \
    services/documents/xlsx_edit.py \
    services/documents/xlsx_formulas.py \
    services/documents/xlsx_model.py \
    services/documents/xlsx_moves.py \
    services/documents/xlsx_preservation.py \
    ./api/services/documents/
COPY --from=api \
    services/documents/operations/__init__.py \
    services/documents/operations/common.py \
    ./api/services/documents/operations/
COPY --from=api \
    utils/text_window.py \
    utils/worker_frames.py \
    ./api/utils/
COPY compute ./compute
RUN python -m compileall -q /app

# What the start-up check reads.
COPY --from=api services/documents/templates/default.xlsx ./ready/workbook.xlsx
RUN python -c "import duckdb; duckdb.sql(\"COPY (SELECT 42 AS answer) TO '/app/ready/table.parquet' (FORMAT PARQUET)\")"

USER 1001:1001
EXPOSE 8080

# --- Tests: run on Linux in Docker (make compute-check) ---
FROM runtime AS test

USER root
RUN pip install --no-cache-dir --target /opt/test pytest==9.2.0
USER 1001:1001
COPY --from=driver driver_testing ./driver_testing
COPY tests ./tests
ENV PYTHONPATH=/opt/test \
    RENDERER_TEST_CONTAINER=1
CMD ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests"]

# --- Production ---
FROM runtime AS production

CMD ["python", "-m", "compute"]
