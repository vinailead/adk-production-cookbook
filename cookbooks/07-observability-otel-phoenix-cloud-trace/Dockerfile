FROM python:3.12-slim AS builder
WORKDIR /workspace
RUN pip install --no-cache-dir uv==0.6.14
COPY pyproject.toml .python-version ./
COPY packages/adk-resilience ./packages/adk-resilience
COPY cookbooks/02-knowledge-compiled-rag ./cookbooks/02-knowledge-compiled-rag
COPY cookbooks/07-observability-otel-phoenix-cloud-trace ./cookbooks/07-observability-otel-phoenix-cloud-trace
RUN uv sync --package cookbook-07-observability-otel-phoenix-cloud-trace --no-dev

FROM python:3.12-slim AS runtime
WORKDIR /app
RUN useradd --create-home --shell /bin/bash appuser
COPY --from=builder /workspace/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PORT=8007
USER appuser
EXPOSE 8007
CMD ["uvicorn", "r07_observability.main:app", "--host", "0.0.0.0", "--port", "8007"]
