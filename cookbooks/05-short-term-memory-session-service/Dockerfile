FROM python:3.12-slim AS builder
WORKDIR /workspace
RUN pip install --no-cache-dir uv==0.6.14
COPY pyproject.toml .python-version ./
COPY packages/adk-resilience ./packages/adk-resilience
COPY cookbooks/02-knowledge-compiled-rag ./cookbooks/02-knowledge-compiled-rag
COPY cookbooks/05-short-term-memory-session-service ./cookbooks/05-short-term-memory-session-service
RUN uv sync --package cookbook-05-short-term-memory-session-service --no-dev

FROM python:3.12-slim AS runtime
WORKDIR /app
RUN useradd --create-home --shell /bin/bash appuser
COPY --from=builder /workspace/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PORT=8005
USER appuser
EXPOSE 8005
CMD ["uvicorn", "r05_short_memory.main:app", "--host", "0.0.0.0", "--port", "8005"]
