FROM python:3.12-slim AS builder
WORKDIR /workspace
RUN pip install --no-cache-dir uv==0.6.14
COPY pyproject.toml .python-version ./
COPY packages/adk-resilience ./packages/adk-resilience
COPY cookbooks/06-long-term-memory-postgres-memory-bank ./cookbooks/06-long-term-memory-postgres-memory-bank
RUN uv sync --package cookbook-06-long-term-memory-postgres-memory-bank --no-dev

FROM python:3.12-slim AS runtime
WORKDIR /app
RUN useradd --create-home --shell /bin/bash appuser
COPY --from=builder /workspace/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PORT=8006 MEMORY_DB_PATH=/tmp/cloudpulse_r06_memory.db
USER appuser
EXPOSE 8006
CMD ["uvicorn", "r06_long_memory.main:app", "--host", "0.0.0.0", "--port", "8006"]
