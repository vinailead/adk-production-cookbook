FROM python:3.12-slim AS builder
WORKDIR /workspace
RUN pip install --no-cache-dir uv==0.6.14
COPY pyproject.toml .python-version ./
COPY packages/adk-resilience ./packages/adk-resilience
COPY cookbooks/02-knowledge-compiled-rag ./cookbooks/02-knowledge-compiled-rag
COPY cookbooks/03-grounding-live-status ./cookbooks/03-grounding-live-status
RUN uv sync --package cookbook-03-grounding-live-status --no-dev

FROM python:3.12-slim AS runtime
WORKDIR /app
RUN useradd --create-home --shell /bin/bash appuser
COPY --from=builder /workspace/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PORT=8003
USER appuser
EXPOSE 8003
CMD ["uvicorn", "r03_grounding.main:app", "--host", "0.0.0.0", "--port", "8003"]
