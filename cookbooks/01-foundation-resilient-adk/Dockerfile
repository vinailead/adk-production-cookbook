FROM python:3.12-slim AS builder
WORKDIR /workspace
RUN pip install --no-cache-dir uv==0.6.14
COPY pyproject.toml .python-version ./
COPY packages/adk-resilience ./packages/adk-resilience
COPY cookbooks/01-foundation-resilient-adk ./cookbooks/01-foundation-resilient-adk
RUN uv sync --package cookbook-01-foundation-resilient-adk --no-dev

FROM python:3.12-slim AS runtime
WORKDIR /app
RUN useradd --create-home --shell /bin/bash appuser
COPY --from=builder /workspace/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PORT=8001
USER appuser
EXPOSE 8001
CMD ["uvicorn", "r01_foundation.main:app", "--host", "0.0.0.0", "--port", "8001"]
