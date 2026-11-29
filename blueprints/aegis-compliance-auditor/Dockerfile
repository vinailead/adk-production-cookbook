FROM python:3.12-slim AS builder
WORKDIR /workspace
RUN pip install --no-cache-dir uv==0.6.14
COPY pyproject.toml .python-version ./
COPY packages/adk-resilience ./packages/adk-resilience
COPY cookbooks/07-observability-otel-phoenix-cloud-trace ./cookbooks/07-observability-otel-phoenix-cloud-trace
COPY blueprints/aegis-compliance-auditor ./blueprints/aegis-compliance-auditor
RUN uv sync --package blueprint-aegis-compliance-auditor --no-dev

FROM python:3.12-slim AS runtime
WORKDIR /app
RUN useradd --create-home --shell /bin/bash appuser
COPY --from=builder /workspace/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PORT=8021
USER appuser
EXPOSE 8021
CMD ["uvicorn", "bp_aegis_auditor.main:app", "--host", "0.0.0.0", "--port", "8021"]
