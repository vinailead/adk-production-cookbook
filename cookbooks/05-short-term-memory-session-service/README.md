# Short-Term Memory with ADK SessionService

> **Recipe 05 of 10** · Pillar: **Thread Memory** · Domain: **CloudPulse Support & Billing Copilot**

Recipe 04 introduced deterministic multi-agent orchestration, but every request still started from a blank slate. Ask *"Our workspace is on Pro tier with 42 seats"* followed by *"What overage rate applies to us if we add 10 seats next week?"*, and a stateless agent cannot resolve *"us"*.

This recipe adds **short-term thread memory** using Google ADK's `SessionService` (`InMemorySessionService`, swappable for `DatabaseSessionService`).

## What you'll build
- Persistent conversation history scoped by `(user_id, thread_id)`.
- Typed thread metadata (`workspace_tier`, `seat_count`, `turn_count`) returned in `event: done`.
- `GET /threads/{thread_id}` to inspect thread event count and extracted state.
- `DELETE /threads/{thread_id}` to reset a conversation cleanly.

## Prerequisites
- Python 3.12+ and `uv`. Runs offline with $0 spend in `PROVIDER_MODE=mock`.

## Run it
```bash
make dev-r05   # http://localhost:8005
```

## Design decisions
- **Explicit boundary between thread memory and user memory:** Short-term thread state lives only inside one `thread_id` and is intentionally process-local here so engineers can inspect and reset it deterministically. Durable cross-thread memory begins in Recipe 06.

## Failure modes
- **Unbounded thread growth:** Production services should enforce a rolling window or compaction callback after N turns.
- **Cross-user thread collision:** Session lookups always key on `(app_name, user_id, thread_id)` so one user can never read another user's `demo-thread`.

## Test it
```bash
uv run pytest cookbooks/05-short-term-memory-session-service/tests -v
```
