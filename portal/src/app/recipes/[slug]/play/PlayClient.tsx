"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  ExternalLink,
  RefreshCw,
  Send,
  ShieldAlert,
  ShieldCheck,
  Square,
  ThumbsDown,
  ThumbsUp,
  Trash2,
  XCircle,
} from "lucide-react";
import type { RecipeItem } from "@/lib/content";
import { type SseFrame, streamAgentRun } from "@/lib/sse";

interface ProviderHealth {
  name: string;
  model_id: string;
  tier: string;
  state: "open" | "closed";
  cooldown_remaining_s: number;
  consecutive_failures: number;
  total_successes: number;
  total_failures: number;
}

interface CitationItem {
  doc_id: string;
  title: string;
  section: string;
  effective_date: string;
  quote: string;
  origin?: string;
  score?: number;
}

interface BudgetInfo {
  limit_usd: number;
  spent_usd: number;
  remaining_usd: number;
  input_tokens: number;
  output_tokens: number;
  attempts: number;
}

interface FailoverInfo {
  from_provider: string;
  to_provider: string;
  reason: string;
  attempt: number;
}

interface RouteInfo {
  route: string;
  agents_invoked: string[];
  token_cap: number;
  reason: string;
}

interface GuardrailInfo {
  allowed: boolean;
  stage: string;
  rule: string;
  reason: string;
}

interface ApprovalInfo {
  approval_id: string;
  invoice_id: string;
  action_type: string;
  amount_usd: number;
  reason: string;
  requires_manager_approval: boolean;
  policy_note: string;
  status: string;
  mcp_receipt_id?: string | null;
}

interface MemoryItem {
  key: string;
  value: string;
  updated_at: string;
}

interface EvalReportInfo {
  run_id: string;
  total: number;
  passed: number;
  failed: number;
  critical_failures: number;
  pass_rate: number;
  gate_verdict: string;
  results: Array<{
    scenario_id: string;
    category: string;
    persona: string;
    passed: boolean;
    latency_ms: number;
    provider_used: string;
  }>;
}

export function PlayClient({
  recipe,
  defaultBaseUrl,
}: {
  recipe: RecipeItem;
  defaultBaseUrl: string;
}) {
  const [baseUrl, setBaseUrl] = useState(defaultBaseUrl);
  const [message, setMessage] = useState(recipe.starterPrompts[0] || "");
  const [threadId, setThreadId] = useState("demo-thread");
  const [userId, setUserId] = useState("demo-user");
  const [maxBudgetUsd, setMaxBudgetUsd] = useState("0.05");
  const [simulateGeminiOutage, setSimulateGeminiOutage] = useState(false);

  const [running, setRunning] = useState(false);
  const [phase, setPhase] = useState<string>("idle");
  const [outputText, setOutputText] = useState("");
  const [errorText, setErrorText] = useState<string | null>(null);
  const [providerUsed, setProviderUsed] = useState<string | null>(null);
  const [groundingLabel, setGroundingLabel] = useState<string | null>(null);
  const [routeInfo, setRouteInfo] = useState<RouteInfo | null>(null);
  const [traceId, setTraceId] = useState<string | null>(null);
  const [feedbackSent, setFeedbackSent] = useState<string | null>(null);
  const [guardrail, setGuardrail] = useState<GuardrailInfo | null>(null);
  const [approval, setApproval] = useState<ApprovalInfo | null>(null);
  const [evalReport, setEvalReport] = useState<EvalReportInfo | null>(null);
  const [memories, setMemories] = useState<MemoryItem[]>([]);
  const [failovers, setFailovers] = useState<FailoverInfo[]>([]);
  const [citations, setCitations] = useState<CitationItem[]>([]);
  const [budget, setBudget] = useState<BudgetInfo | null>(null);
  const [events, setEvents] = useState<SseFrame[]>([]);
  const [actionNotice, setActionNotice] = useState<string | null>(null);

  const [healthStatus, setHealthStatus] = useState<"checking" | "ok" | "offline">("checking");
  const [readyStatus, setReadyStatus] = useState<string>("checking…");
  const [providers, setProviders] = useState<ProviderHealth[]>([]);

  const abortRef = useRef<AbortController | null>(null);
  const cleanBase = baseUrl.replace(/\/+$/, "");
  const startCmd = recipe.number === "BP" ? "make dev-blueprint" : `make dev-r${recipe.number}`;

  const pollDiagnostics = useCallback(async () => {
    const clean = baseUrl.replace(/\/+$/, "");
    try {
      const [hRes, rRes, pRes] = await Promise.all([
        fetch(`${clean}/healthz`),
        fetch(`${clean}/readyz`),
        fetch(`${clean}/providers`),
      ]);
      setHealthStatus(hRes.ok ? "ok" : "offline");
      if (rRes.ok) {
        const rJson = (await rRes.json()) as { status?: string; provider_mode?: string };
        setReadyStatus(`${rJson.status || "ready"} (${rJson.provider_mode || "mock"})`);
      } else {
        setReadyStatus(`HTTP ${rRes.status}`);
      }
      if (pRes.ok) {
        const pJson = (await pRes.json()) as { providers?: ProviderHealth[] };
        setProviders(pJson.providers || []);
      }
    } catch {
      setHealthStatus("offline");
      setReadyStatus(`unreachable — run ${startCmd}`);
      setProviders([]);
    }
  }, [baseUrl, startCmd]);

  useEffect(() => {
    void pollDiagnostics();
    const timer = setInterval(() => void pollDiagnostics(), 10_000);
    return () => clearInterval(timer);
  }, [pollDiagnostics]);

  const handleRun = async (overrideMessage?: string) => {
    const promptToSend = (overrideMessage ?? message).trim();
    if (!promptToSend || running) return;
    if (overrideMessage !== undefined) setMessage(overrideMessage);

    setRunning(true);
    setPhase("connecting");
    setOutputText("");
    setErrorText(null);
    setActionNotice(null);
    setProviderUsed(null);
    setGroundingLabel(null);
    setRouteInfo(null);
    setTraceId(null);
    setFeedbackSent(null);
    setGuardrail(null);
    setApproval(null);
    setEvalReport(null);
    setFailovers([]);
    setCitations([]);
    setBudget(null);
    setEvents([]);

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      await streamAgentRun({
        baseUrl,
        message: promptToSend,
        threadId,
        userId,
        maxBudgetUsd: Number.parseFloat(maxBudgetUsd) || 0.05,
        simulateFailure: simulateGeminiOutage ? "gemini" : undefined,
        signal: controller.signal,
        onFrame: (frame) => {
          setEvents((prev) => [...prev, frame]);
          const data = frame.data;
          if (frame.event === "status" && typeof data.phase === "string") {
            setPhase(data.phase);
            if (typeof data.trace_id === "string") setTraceId(data.trace_id);
          } else if (frame.event === "route") {
            setRouteInfo(data as unknown as RouteInfo);
          } else if (frame.event === "guardrail") {
            setGuardrail(data as unknown as GuardrailInfo);
          } else if (frame.event === "approval_required") {
            setApproval(data as unknown as ApprovalInfo);
          } else if (frame.event === "eval_report") {
            setEvalReport(data as unknown as EvalReportInfo);
          } else if (frame.event === "memory") {
            setMemories((data.items as MemoryItem[] | undefined) || []);
          } else if (frame.event === "provider_failover") {
            setFailovers((prev) => [...prev, data as unknown as FailoverInfo]);
          } else if (frame.event === "sources") {
            setCitations((data.citations as CitationItem[] | undefined) || []);
            const gm =
              (data.grounding_mode as string | undefined) ||
              (data.grounding_status as string | undefined) ||
              null;
            setGroundingLabel(gm);
          } else if (frame.event === "token" && typeof data.text === "string") {
            setOutputText((prev) => prev + data.text);
          } else if (frame.event === "budget") {
            setBudget(data as unknown as BudgetInfo);
          } else if (frame.event === "done") {
            setPhase("done");
            if (typeof data.provider_used === "string") setProviderUsed(data.provider_used);
            if (typeof data.trace_id === "string") setTraceId(data.trace_id);
            const gm =
              (data.grounding_mode as string | undefined) ||
              (data.grounding_status as string | undefined);
            if (gm) setGroundingLabel(gm);
          } else if (frame.event === "error") {
            setPhase("error");
            setErrorText(String(data.message || "Agent returned an error."));
          }
        },
      });
    } catch (err) {
      if ((err as Error).name !== "AbortError") {
        setPhase("error");
        setErrorText(
          `Request failed: ${(err as Error).message}. Make sure the backend is running (${startCmd}).`
        );
      } else {
        setPhase("aborted");
      }
    } finally {
      setRunning(false);
      abortRef.current = null;
      void pollDiagnostics();
    }
  };

  const handleResetThread = async () => {
    try {
      const res = await fetch(
        `${cleanBase}/threads/${encodeURIComponent(threadId)}?user_id=${encodeURIComponent(userId)}`,
        { method: "DELETE" }
      );
      if (res.ok) {
        setActionNotice(`Thread "${threadId}" cleared.`);
      }
    } catch {
      setActionNotice("Could not reach DELETE /threads endpoint.");
    }
  };

  const handleFeedback = async (score: 1 | -1) => {
    if (!traceId) return;
    try {
      const res = await fetch(`${cleanBase}/feedback`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ trace_id: traceId, score, comment: "Submitted via /play console" }),
      });
      if (res.ok) {
        setFeedbackSent(score === 1 ? "Recorded 👍 feedback on trace." : "Recorded 👎 feedback on trace.");
      }
    } catch {
      setFeedbackSent("Failed to record feedback.");
    }
  };

  const handleApprovalDecision = async (decision: "approve" | "reject") => {
    if (!approval) return;
    try {
      const res = await fetch(`${cleanBase}/approvals/${approval.approval_id}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ decision, reviewer: `${userId}@cloudpulse.io` }),
      });
      if (res.ok) {
        const updated = (await res.json()) as ApprovalInfo;
        setApproval(updated);
      } else {
        const err = (await res.json()) as { detail?: string };
        setActionNotice(err.detail || `Approval decision returned HTTP ${res.status}`);
      }
    } catch {
      setActionNotice("Failed to submit approval decision.");
    }
  };

  return (
    <div className="play-grid">
      <div style={{ display: "flex", flexDirection: "column", gap: "1.25rem" }}>
        <div className="panel">
          <div className="panel-head">
            <span>Agent Console · POST /agent/run</span>
            <span className={`badge ${phase === "error" ? "badge-danger" : phase === "done" ? "badge-accent" : ""}`}>
              {phase}
            </span>
          </div>
          <div className="panel-body" style={{ display: "flex", flexDirection: "column", gap: "1rem" }}>
            <label
              style={{
                display: "flex",
                alignItems: "center",
                justifyContent: "space-between",
                gap: "0.75rem",
                padding: "0.65rem 0.85rem",
                borderRadius: "6px",
                border: simulateGeminiOutage ? "1px solid var(--amber-border)" : "1px solid var(--edge)",
                background: simulateGeminiOutage ? "var(--amber-soft)" : "var(--surface-elevated)",
                cursor: "pointer",
              }}
            >
              <span style={{ display: "flex", alignItems: "center", gap: "0.55rem", fontSize: "0.86rem" }}>
                <ShieldAlert size={16} style={{ color: "var(--amber)", flexShrink: 0 }} />
                <span>
                  <strong>Simulate Primary Gemini Outage</strong>{" "}
                  <span className="mono" style={{ fontSize: "0.74rem", color: "var(--ink-soft)" }}>
                    (X-Simulate-Provider-Failure: gemini)
                  </span>
                </span>
              </span>
              <input
                type="checkbox"
                checked={simulateGeminiOutage}
                onChange={(e) => setSimulateGeminiOutage(e.target.checked)}
              />
            </label>

            <div>
              <div className="mono" style={{ fontSize: "0.72rem", color: "var(--ink-dim)", marginBottom: "0.45rem", textTransform: "uppercase" }}>
                Starter Prompts
              </div>
              <div className="prompt-chips">
                {recipe.starterPrompts.map((prompt) => (
                  <button
                    key={prompt}
                    type="button"
                    className="prompt-chip"
                    onClick={() => void handleRun(prompt)}
                    disabled={running}
                  >
                    ▸ {prompt}
                  </button>
                ))}
              </div>
            </div>

            <div>
              <label
                htmlFor="prompt-input"
                className="mono"
                style={{ display: "block", fontSize: "0.72rem", color: "var(--ink-dim)", marginBottom: "0.4rem", textTransform: "uppercase" }}
              >
                Message
              </label>
              <textarea
                id="prompt-input"
                className="textarea"
                value={message}
                onChange={(e) => setMessage(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    void handleRun();
                  }
                }}
                placeholder="Ask CloudPulse Support & Billing Copilot..."
              />
            </div>

            <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: "0.75rem", flexWrap: "wrap" }}>
              <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
                {recipe.number === "05" && (
                  <button type="button" className="btn" onClick={() => void handleResetThread()}>
                    <Trash2 size={13} /> Reset Thread
                  </button>
                )}
                {actionNotice && (
                  <span className="mono" style={{ fontSize: "0.74rem", color: "var(--accent)" }}>
                    {actionNotice}
                  </span>
                )}
              </div>
              <div style={{ display: "flex", gap: "0.5rem" }}>
                {running && (
                  <button type="button" className="btn" onClick={() => abortRef.current?.abort()}>
                    <Square size={13} /> Stop
                  </button>
                )}
                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={() => void handleRun()}
                  disabled={running || !message.trim()}
                >
                  <Send size={13} /> {running ? "Streaming…" : "Send Request"}
                </button>
              </div>
            </div>
          </div>
        </div>

        {/* Route Decision Banner (Recipe 04) */}
        {routeInfo && (
          <div className="panel" style={{ borderColor: "var(--accent-border)" }}>
            <div className="panel-body" style={{ fontSize: "0.86rem" }}>
              <strong>Deterministic Route:</strong>{" "}
              <span className="badge badge-accent">{routeInfo.route}</span>{" "}
              <span className="mono" style={{ fontSize: "0.76rem", color: "var(--ink-soft)" }}>
                agents: {routeInfo.agents_invoked.join(" → ")} · cap: {routeInfo.token_cap} tok
              </span>
              <div style={{ marginTop: "0.3rem", color: "var(--ink-soft)" }}>{routeInfo.reason}</div>
            </div>
          </div>
        )}

        {/* Guardrail Verdict Banner (Recipe 08) */}
        {guardrail && (
          <div
            className="panel"
            style={{
              borderColor: guardrail.allowed ? "var(--accent-border)" : "var(--danger)",
              background: guardrail.allowed ? "var(--accent-soft)" : "var(--danger-soft)",
            }}
          >
            <div className="panel-body" style={{ display: "flex", alignItems: "center", gap: "0.7rem", fontSize: "0.88rem" }}>
              {guardrail.allowed ? (
                <ShieldCheck size={18} style={{ color: "var(--accent)", flexShrink: 0 }} />
              ) : (
                <ShieldAlert size={18} style={{ color: "var(--danger)", flexShrink: 0 }} />
              )}
              <div>
                <strong>
                  ADK Guardrail ({guardrail.stage} · {guardrail.rule}):
                </strong>{" "}
                {guardrail.reason}
              </div>
            </div>
          </div>
        )}

        {/* Interactive Approval Card (Recipe 09) */}
        {approval && (
          <div className="panel" style={{ borderColor: "var(--amber-border)" }}>
            <div className="panel-head">
              <span>MCP Action Approval Gate · {approval.approval_id}</span>
              <span className={`badge ${approval.status === "approved_executed" ? "badge-accent" : approval.status === "rejected" ? "badge-danger" : "badge-amber"}`}>
                {approval.status}
              </span>
            </div>
            <div className="panel-body" style={{ display: "flex", flexDirection: "column", gap: "0.65rem", fontSize: "0.88rem" }}>
              <div>
                <strong>{approval.action_type.toUpperCase()}</strong> of{" "}
                <strong>${approval.amount_usd.toFixed(2)}</strong> on invoice{" "}
                <code>{approval.invoice_id}</code>
              </div>
              <div style={{ color: "var(--ink-soft)" }}>{approval.policy_note}</div>
              {approval.mcp_receipt_id && (
                <div className="mono" style={{ fontSize: "0.78rem", color: "var(--accent)" }}>
                  MCP Executed Receipt: <strong>{approval.mcp_receipt_id}</strong>
                </div>
              )}
              {approval.status === "pending_approval" && (
                <div style={{ display: "flex", gap: "0.6rem", marginTop: "0.25rem" }}>
                  <button
                    type="button"
                    className="btn btn-primary"
                    onClick={() => void handleApprovalDecision("approve")}
                  >
                    <CheckCircle2 size={14} /> Approve &amp; Execute MCP
                  </button>
                  <button
                    type="button"
                    className="btn"
                    onClick={() => void handleApprovalDecision("reject")}
                  >
                    <XCircle size={14} /> Reject Proposal
                  </button>
                </div>
              )}
            </div>
          </div>
        )}

        {/* Pre-Production Eval Gate Scorecard (Recipe 10) */}
        {evalReport && (
          <div className="panel" style={{ borderColor: evalReport.gate_verdict === "PASS" ? "var(--accent-border)" : "var(--danger)" }}>
            <div className="panel-head">
              <span>ADK Eval Release Gate · {evalReport.run_id}</span>
              <span className={`badge ${evalReport.gate_verdict === "PASS" ? "badge-accent" : "badge-danger"}`}>
                {evalReport.gate_verdict} ({evalReport.passed}/{evalReport.total})
              </span>
            </div>
            <div className="panel-body" style={{ display: "flex", flexDirection: "column", gap: "0.45rem" }}>
              {evalReport.results.map((r) => (
                <div
                  key={r.scenario_id}
                  className="event-row"
                  style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: "0.5rem" }}
                >
                  <div>
                    <strong>{r.scenario_id}</strong>{" "}
                    <span style={{ color: "var(--ink-dim)" }}>({r.category} · {r.persona})</span>
                  </div>
                  <div style={{ display: "flex", alignItems: "center", gap: "0.45rem" }}>
                    <span style={{ color: "var(--ink-dim)" }}>{r.latency_ms.toFixed(0)}ms</span>
                    <span className={`badge ${r.passed ? "badge-accent" : "badge-danger"}`}>
                      {r.passed ? "PASS" : "FAIL"}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Failover Banner */}
        {failovers.length > 0 && (
          <div className="panel" style={{ borderColor: "var(--amber-border)", background: "var(--amber-soft)" }}>
            <div className="panel-body" style={{ display: "flex", alignItems: "center", gap: "0.75rem" }}>
              <AlertTriangle size={18} style={{ color: "var(--amber)", flexShrink: 0 }} />
              <div style={{ fontSize: "0.88rem" }}>
                <strong>Cross-Provider Failover Triggered:</strong>{" "}
                {failovers.map((f, i) => (
                  <span key={`${f.from_provider}-${i}`} className="mono" style={{ fontSize: "0.8rem" }}>
                    {f.from_provider} ✕ ({f.reason}) → <strong>{f.to_provider} ✓</strong>{" "}
                  </span>
                ))}
              </div>
            </div>
          </div>
        )}

        {/* Response Output */}
        <div className="panel">
          <div className="panel-head">
            <span>Streamed Response</span>
            <div style={{ display: "flex", gap: "0.45rem", alignItems: "center" }}>
              {providerUsed && <span className="badge badge-accent">served by {providerUsed}</span>}
              {groundingLabel && (
                <span className={`badge ${groundingLabel === "not_determinable" ? "badge-amber" : "badge-accent"}`}>
                  {groundingLabel}
                </span>
              )}
            </div>
          </div>
          <div className="panel-body">
            {errorText && (
              <div style={{ padding: "0.75rem", borderRadius: "6px", background: "var(--danger-soft)", color: "var(--danger)", fontSize: "0.88rem", marginBottom: outputText ? "0.85rem" : 0 }}>
                {errorText}
              </div>
            )}
            {outputText ? (
              <div style={{ whiteSpace: "pre-wrap", fontSize: "0.95rem", lineHeight: 1.65 }}>{outputText}</div>
            ) : (
              !errorText && (
                <div className="mono" style={{ fontSize: "0.8rem", color: "var(--ink-dim)" }}>
                  Awaiting response stream. Click a starter prompt or press Enter to invoke{" "}
                  <code>POST /agent/run</code>.
                </div>
              )
            )}

            {/* Trace & Feedback bar (Recipe 07) */}
            {traceId && (
              <div
                style={{
                  marginTop: "0.9rem",
                  paddingTop: "0.75rem",
                  borderTop: "1px solid var(--edge)",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  flexWrap: "wrap",
                  gap: "0.5rem",
                }}
              >
                <a
                  href={`${cleanBase}/traces/${traceId}`}
                  target="_blank"
                  rel="noreferrer"
                  className="mono"
                  style={{ fontSize: "0.74rem", color: "var(--accent)" }}
                >
                  trace_id: {traceId.slice(0, 16)}… ↗
                </a>
                <div style={{ display: "flex", alignItems: "center", gap: "0.45rem" }}>
                  <button type="button" className="btn" onClick={() => void handleFeedback(1)}>
                    <ThumbsUp size={13} /> Good
                  </button>
                  <button type="button" className="btn" onClick={() => void handleFeedback(-1)}>
                    <ThumbsDown size={13} /> Bad
                  </button>
                  {feedbackSent && (
                    <span className="mono" style={{ fontSize: "0.72rem", color: "var(--ink-soft)" }}>
                      {feedbackSent}
                    </span>
                  )}
                </div>
              </div>
            )}

            {budget && (
              <div
                className="mono"
                style={{
                  marginTop: "0.85rem",
                  paddingTop: "0.75rem",
                  borderTop: "1px solid var(--edge)",
                  fontSize: "0.74rem",
                  color: "var(--ink-soft)",
                  display: "flex",
                  flexWrap: "wrap",
                  gap: "1rem",
                }}
              >
                <span>tokens: {budget.input_tokens} in / {budget.output_tokens} out</span>
                <span>spend: ${budget.spent_usd.toFixed(6)} / ${budget.limit_usd.toFixed(4)}</span>
                <span>attempts: {budget.attempts}</span>
              </div>
            )}
          </div>
        </div>

        {/* Durable Memories Drawer (Recipe 06) */}
        {memories.length > 0 && (
          <div className="panel">
            <div className="panel-head">
              <span>Durable User Memories ({memories.length})</span>
              <span>user: {userId}</span>
            </div>
            <div className="panel-body" style={{ display: "flex", flexDirection: "column", gap: "0.5rem" }}>
              {memories.map((m) => (
                <div key={m.key} className="event-row">
                  <strong style={{ color: "var(--accent)" }}>{m.key}:</strong> {m.value}
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Typed Citations Drawer */}
        {citations.length > 0 && (
          <div className="panel">
            <div className="panel-head">
              <span>Typed Citations ({citations.length})</span>
              <span>event: sources</span>
            </div>
            <div className="panel-body" style={{ display: "flex", flexDirection: "column", gap: "0.75rem" }}>
              {citations.map((cit, i) => (
                <div key={`${cit.doc_id}-${i}`} style={{ padding: "0.75rem", border: "1px solid var(--edge)", borderRadius: "6px", background: "var(--bg)" }}>
                  <div style={{ display: "flex", justifyContent: "space-between", gap: "0.5rem", flexWrap: "wrap", marginBottom: "0.35rem" }}>
                    <span className="mono" style={{ fontSize: "0.78rem", fontWeight: 700, color: "var(--accent)" }}>
                      {cit.doc_id} · {cit.title}
                    </span>
                    <div style={{ display: "flex", gap: "0.35rem" }}>
                      {cit.origin && (
                        <span className={`badge ${cit.origin.startsWith("live") ? "badge-amber" : "badge-accent"}`}>
                          {cit.origin}
                        </span>
                      )}
                      <span className="badge">{cit.effective_date}</span>
                    </div>
                  </div>
                  <div style={{ fontSize: "0.86rem", color: "var(--ink-soft)" }}>{cit.quote}</div>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Right column: Settings + Diagnostics + Raw SSE Event Log */}
      <div style={{ display: "flex", flexDirection: "column", gap: "1.25rem" }}>
        <div className="panel">
          <div className="panel-head">
            <span>Connection Settings</span>
            <button type="button" className="btn" style={{ padding: "0.2rem 0.5rem" }} onClick={() => void pollDiagnostics()}>
              <RefreshCw size={12} /> Poll
            </button>
          </div>
          <div className="panel-body" style={{ display: "flex", flexDirection: "column", gap: "0.7rem" }}>
            <label>
              <span className="mono" style={{ display: "block", fontSize: "0.68rem", color: "var(--ink-dim)", marginBottom: "0.25rem" }}>
                BACKEND URL
              </span>
              <input className="input mono" value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} />
            </label>
            <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0.5rem" }}>
              <label>
                <span className="mono" style={{ display: "block", fontSize: "0.68rem", color: "var(--ink-dim)", marginBottom: "0.25rem" }}>
                  THREAD ID
                </span>
                <input className="input mono" value={threadId} onChange={(e) => setThreadId(e.target.value)} />
              </label>
              <label>
                <span className="mono" style={{ display: "block", fontSize: "0.68rem", color: "var(--ink-dim)", marginBottom: "0.25rem" }}>
                  MAX BUDGET ($)
                </span>
                <input className="input mono" value={maxBudgetUsd} onChange={(e) => setMaxBudgetUsd(e.target.value)} />
              </label>
            </div>
            <label>
              <span className="mono" style={{ display: "block", fontSize: "0.68rem", color: "var(--ink-dim)", marginBottom: "0.25rem" }}>
                USER ID
              </span>
              <input className="input mono" value={userId} onChange={(e) => setUserId(e.target.value)} />
            </label>
          </div>
        </div>

        <div className="panel">
          <div className="panel-head">
            <span style={{ display: "inline-flex", alignItems: "center", gap: "0.4rem" }}>
              <Activity size={13} /> Diagnostics
            </span>
            <span className={`badge ${healthStatus === "ok" ? "badge-accent" : "badge-danger"}`}>{healthStatus}</span>
          </div>
          <div className="panel-body" style={{ display: "flex", flexDirection: "column", gap: "0.65rem" }}>
            <div className="mono" style={{ fontSize: "0.76rem", color: "var(--ink-soft)" }}>
              <strong>/readyz:</strong> {readyStatus}
            </div>
            {providers.length > 0 && (
              <div style={{ display: "flex", flexDirection: "column", gap: "0.4rem" }}>
                <div className="mono" style={{ fontSize: "0.68rem", color: "var(--ink-dim)", textTransform: "uppercase" }}>
                  Provider Circuits (/providers)
                </div>
                {providers.map((p) => (
                  <div key={p.name} style={{ display: "flex", justifyContent: "space-between", alignItems: "center", padding: "0.45rem 0.6rem", borderRadius: "4px", border: "1px solid var(--edge)", background: "var(--bg)", fontSize: "0.76rem" }} className="mono">
                    <div>
                      <strong>{p.name}</strong> <span style={{ color: "var(--ink-dim)" }}>({p.tier})</span>
                      <div style={{ fontSize: "0.68rem", color: "var(--ink-dim)" }}>ok:{p.total_successes} · fail:{p.total_failures}</div>
                    </div>
                    <span className={`badge ${p.state === "closed" ? "badge-accent" : "badge-danger"}`}>{p.state}</span>
                  </div>
                ))}
              </div>
            )}
            <div style={{ display: "flex", gap: "0.5rem", flexWrap: "wrap", paddingTop: "0.35rem" }}>
              <a href={`${cleanBase}/metrics`} target="_blank" rel="noreferrer" className="btn">
                /metrics <ExternalLink size={12} />
              </a>
              <a href={`${cleanBase}/docs`} target="_blank" rel="noreferrer" className="btn">
                /docs <ExternalLink size={12} />
              </a>
            </div>
          </div>
        </div>

        <div className="panel">
          <div className="panel-head">
            <span>Raw SSE Event Log</span>
            <span>{events.length} frames</span>
          </div>
          <div className="panel-body">
            {events.length === 0 ? (
              <div className="mono" style={{ fontSize: "0.76rem", color: "var(--ink-dim)" }}>
                Awaiting first SSE event…
              </div>
            ) : (
              <div className="event-log">
                {events.map((ev, idx) => (
                  <div key={idx} className="event-row">
                    <div style={{ display: "flex", justifyContent: "space-between", marginBottom: "0.2rem" }}>
                      <strong style={{ color: ev.event === "provider_failover" || ev.event === "approval_required" ? "var(--amber)" : ev.event === "error" ? "var(--danger)" : "var(--accent)" }}>
                        {ev.event}
                      </strong>
                      <span style={{ color: "var(--ink-dim)" }}>{ev.receivedAt}</span>
                    </div>
                    <div style={{ color: "var(--ink-soft)" }}>{JSON.stringify(ev.data)}</div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
