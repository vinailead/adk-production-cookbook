# Durable Customer Memory with SQLite & Postgres

> **Recipe 06 of 10** · Pillar: **User Memory** · Domain: **CloudPulse Support & Billing Copilot**

Recipe 05 remembered turns inside a single `thread_id`. Once the customer starts a new support ticket tomorrow, thread memory is gone.

This recipe adds **durable cross-thread customer memory** scoped strictly by `user_id` (SQLite locally for zero-setup dev; Postgres / `VertexAiMemoryBankService` in cloud deployments).

## What you'll build
- Durable `user_memories(user_id, mem_key, mem_value, updated_at)` storage surviving fresh threads and restarts.
- Native ADK tools (`save_user_preference`, `recall_user_memories`) whose `user_id` is injected server-side via `ContextVar` — never trusted from LLM tool arguments.
- Explicit CRUD endpoints: `GET /memories/{user_id}`, `POST /memories/{user_id}`, `DELETE /memories/{user_id}` (for GDPR/right-to-erasure compliance).

## Prerequisites
- Python 3.12+ and `uv`. Runs offline with $0 spend in `PROVIDER_MODE=mock`.

## Run it
```bash
make dev-r06   # http://localhost:8006
```

## Design decisions
- **Server-owned identity scope:** The LLM never passes `user_id` to `save_user_preference` or `recall_user_memories`; FastAPI binds the authenticated user ID via `ContextVar`, preventing prompt-injected cross-tenant memory exfiltration.
- **Explicit right-to-erasure (`DELETE /memories/{user_id}`):** Durable memory must always ship with inspect and delete endpoints.

## Failure modes
- **Cross-tenant leakage:** Tested explicitly in `test_recipe06.py` by verifying `bob` cannot recall memories stored by `alice`.

## Test it
```bash
uv run pytest cookbooks/06-long-term-memory-postgres-memory-bank/tests -v
```
