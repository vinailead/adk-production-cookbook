# __PILLAR__ Recipe on Google ADK

> **Recipe __NUMBER__ of 10** · Pillar: **__PILLAR__**

## What you'll build
Describe the incremental capability added in Recipe __NUMBER__.

## Prerequisites
- Python 3.12+ and `uv`

## Run it
```bash
PROVIDER_MODE=mock uv run uvicorn app.main:app --reload --port __PORT__
```

## Design decisions
- Inherits `adk-resilience` failover, budget guard, and security headers.

## Failure modes
- Document key failure modes and fallback behavior.

## Test it
```bash
uv run pytest tests -v
```
