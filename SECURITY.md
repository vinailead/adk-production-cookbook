# Security Policy

## Reporting a Vulnerability
If you discover a security vulnerability in this repository, please open a private security advisory on GitHub ([Security Advisories](https://github.com/vinailead/adk-production-cookbook/security/advisories)) rather than filing a public issue.

## Security Architecture & Controls Implemented

Every recipe and blueprint in this repository inherits the shared security boundary in `packages/adk-resilience`:

1. **Input & Recursive Output Sanitization (`packages/adk-resilience/src/adk_resilience/security.py`):**
   - Incoming prompts are validated (`MAX_INPUT_CHARS = 8000`), stripped of control characters, and redacted for common secret formats (Gemini `AIza...`, Anthropic `sk-ant-...`, generic `sk-...`, Bearer tokens, SSNs, and card numbers).
   - Every SSE payload passes through `sanitize_recursive()` walking nested `dict` and `list` values before serialization.
2. **Error Privacy (`tests/test_error_privacy.py` in every recipe):**
   - Unhandled exceptions and upstream provider outages emit typed, privacy-safe SSE error codes (`providers_unavailable`, `budget_exceeded`, `invalid_provider_request`, `internal_error`) without stack traces or credentials.
3. **Hard ADK Lifecycle Guardrails (`cookbooks/08-guardrails-adk-callbacks-model-armor` & Blueprint):**
   - `before_model_callback` short-circuits prompt-injection and off-topic/unsafe requests at **0 LLM attempts**.
   - `after_model_callback` scrubs secrets prior to response emission.
4. **Human-in-the-Loop Financial Boundary (`cookbooks/09-actions-mcp-human-approval` & Blueprint):**
   - The LLM can only propose billing credits/refunds (`propose_billing_action`); FastAPI enforces policy caps (`CP-REF-003`), explicit human approval (`POST /approvals/{id}`), `409 Conflict` idempotency, and immutable audit logging.
5. **Telemetry & Span Redaction (`cookbooks/07-observability-otel-phoenix-cloud-trace`):**
   - OpenTelemetry span attributes are redacted for secrets and truncated to `<= 120` characters (below typical prompt lengths).
6. **Transport & CI Least Privilege:**
   - Security headers (`X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Cache-Control: no-store`), sliding-window rate limiting, and explicit non-wildcard CORS allowlists.
   - Disable `ENABLE_CHAOS_HEADERS=false` in any internet-facing deployment.
   - GitHub Actions CI runs with `permissions: contents: read`, SHA-pinned actions, and dummy placeholder API keys only ($0 spend).
