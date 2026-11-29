FROM python:3.12-slim AS builder
WORKDIR /workspace
RUN pip install --no-cache-dir uv==0.6.14
COPY pyproject.toml .python-version ./
COPY packages/adk-resilience ./packages/adk-resilience
COPY cookbooks ./cookbooks
COPY blueprints/cloudpulse-ops-command-center ./blueprints/cloudpulse-ops-command-center
RUN uv sync --package blueprint-cloudpulse-ops-command-center --no-dev

FROM python:3.12-slim AS runtime
WORKDIR /app
RUN useradd --create-home --shell /bin/bash appuser
COPY --from=builder /workspace/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PORT=8020 MEMORY_DB_PATH=/tmp/cloudpulse_blueprint_memory.db
USER appuser
EXPOSE 8020
CMD ["uvicorn", "bp_cloudpulse_ops.main:app", "--host", "0.0.0.0", "--port", "8020"]
