FROM python:3.12-slim AS builder
WORKDIR /workspace
RUN pip install --no-cache-dir uv==0.6.14
COPY pyproject.toml .python-version ./
COPY packages/adk-resilience ./packages/adk-resilience
COPY cookbooks/09-actions-mcp-human-approval ./cookbooks/09-actions-mcp-human-approval
RUN uv sync --package cookbook-09-actions-mcp-human-approval --no-dev

FROM python:3.12-slim AS runtime
WORKDIR /app
RUN useradd --create-home --shell /bin/bash appuser
COPY --from=builder /workspace/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1 PORT=8009
USER appuser
EXPOSE 8009
CMD ["uvicorn", "r09_actions_mcp.main:app", "--host", "0.0.0.0", "--port", "8009"]
