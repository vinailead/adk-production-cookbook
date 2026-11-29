"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
  BarChart3,
  CheckCircle2,
  ExternalLink,
  GitFork,
  RefreshCw,
  Send,
  ShieldAlert,
  ShieldCheck,
  Square,
  ThumbsDown,
  ThumbsUp,
  XCircle,
} from "lucide-react";
import type { BlueprintItem } from "@/lib/content";
import { type SseFrame, streamAgentRun } from "@/lib/sse";

interface StageMeta {
  stage_id: "01_prototype" | "02_grounded" | "03_optimized" | "04_production";
  label: string;
  tagline: string;
  fork_file: string;
  framework_pillars: string[];
}

const STAGES: StageMeta[] = [
  {
    stage_id: "01_prototype",
    label: "01 · Prototype",
    tagline: "Single ungrounded agent, single provider — baseline failure benchmark.",
    fork_file: "stages/stage_01_prototype.py",
    framework_pillars: ["Single LlmAgent / Single-Node Graph"],
  },
  {
    stage_id: "02_grounded",
    label: "02 · Grounded",
    tagline: "+ Compiled SOP/Reg KB (Pinecone/Vertex) + Reliability-filtered Live Grounding (Tavily).",
    fork_file: "stages/stage_02_grounded.py",
    framework_pillars: ["Pinecone/Vertex KB", "Tavily Reliability Filter"],
  },
  {
    stage_id: "03_optimized",
    label: "03 · Optimized",
    tagline: "+ Deep Orchestration + OTel/LangSmith Tracing + Multi-Provider Failover.",
    fork_file: "stages/stage_03_optimized.py",
    framework_pillars: ["ADK / LangGraph Deep Agent", "OTel/LangSmith", "Multi-Provider Failover"],
  },
  {
    stage_id: "04_production",
    label: "04 · Production",
    tagline: "+ Zero-Token Guardrails + Human-Approved Jira MCP + 4-Stage Simulation Gate.",
    fork_file: "stages/stage_04_production.py",
    framework_pillars: ["Guardrails AI / ADK Callbacks", "Jira MCP HITL", "Simulation Benchmark"],
  },
];

interface BenchmarkStageSummary {
  stage_id: string;
  label: string;
  passed: number;
  total: number;
  pass_rate: number;
  total_latency_ms: number;
  scenarios: Array<{
    scenario_id: string;
    category: string;
    passed: boolean;
    latency_ms: number;
    provider_used: string;
  }>;
}

interface BenchmarkReport {
  runtime: string;
  scenario_count: number;
  stages: BenchmarkStageSummary[];
}

interface CitationItem {
  doc_id: string;
  title: string;
  section: string;
  effective_date: string;
  quote: string;
  origin?: string;
  reliability_tier?: string;
}

interface ApprovalInfo {
  approval_id: string;
  sop_id: string;
  clause_id: string;
  severity: string;
  title: string;
  policy_note: string;
  status: string;
  jira_ticket_key?: string | null;
}

interface GuardrailInfo {
  allowed: boolean;
  stage: string;
  rule: string;
  reason: string;
}

interface ProviderHealth {
  name: string;
  tier: string;
  state: "open" | "closed";
  total_successes: number;
  total_failures: number;
}

export function AegisPlayClient({
  blueprint,
  defaultBaseUrl,
}: {
  blueprint: BlueprintItem;
  defaultBaseUrl: string;
}) {
  const [baseUrl, setBaseUrl] = useState(defaultBaseUrl);
  const [stage, setStage] = useState<StageMeta["stage_id"]>("04_production");
  const [runtime, setRuntime] = useState<"google-adk" | "langgraph">("google-adk");
  const [message, setMessage] = useState(blueprint.starterPrompts?.[0] || "");
  const [simulateGeminiOutage, setSimulateGeminiOutage] = useState(false);

  const [running, setRunning] = useState(false);
  const [benchmarking, setBenchmarking] = useState(false);
  const [phase, setPhase] = useState("idle");
  const [outputText, setOutputText] = useState("");
  const [errorText, setErrorText] = useState<string | null>(null);
  const [providerUsed, setProviderUsed] = useState<string | null>(null);
  const [traceId, setTraceId] = useState<string | null>(null);
  const [feedbackSent, setFeedbackSent] = useState<string | null>(null);
  const [guardrail, setGuardrail] = useState<GuardrailInfo | null>(null);
  const [approval, setApproval] = useState<ApprovalInfo | null>(null);
  const [citations, setCitations] = useState<CitationItem[]>([]);
  const [filteredUnverified, setFilteredUnverified] = useState<string[]>([]);
  const [failoverText, setFailoverText] = useState<string | null>(null);
  const [graphNodes, setGraphNodes] = useState<string[]>([]);
  const [events, setEvents] = useState<SseFrame[]>([]);
  const [benchmark, setBenchmark] = useState<BenchmarkReport | null>(null);

  const [healthStatus, setHealthStatus] = useState<"checking" | "ok" | "offline">("checking");
  const [readyStatus, setReadyStatus] = useState("checking…");
  const [providers, setProviders] = useState<ProviderHealth[]>([]);

  const abortRef = useRef<AbortController | null>(null);
  const cleanBase = baseUrl.replace(/\/+$/, "");
  const currentStage = STAGES.find((s) => s.stage_id === stage) || STAGES[3];

  const pollDiagnostics = useCallback(async () => {
    const clean = baseUrl.replace(/\/+$/, "");
    try {
      const [h, r, p] = await Promise.all([
        fetch(`${clean}/healthz`),
        fetch(`${clean}/readyz`),
        fetch(`${clean}/providers`),
      ]);
      setHealthStatus(h.ok ? "ok" : "offline");
      if (r.ok) {
        const rj = (await r.json()) as { status?: string; sop_count?: number; framework_clause_count?: number };
        setReadyStatus(`${rj.status} · ${rj.sop_count || 8} SOPs · ${rj.framework_clause_count || 7} clauses`);
      }
      if (p.ok) {
        const pj = (await p.json()) as { providers?: ProviderHealth[] };
        setProviders(pj.providers || []);
      }
    } catch {
      setHealthStatus("offline");
      setReadyStatus("unreachable — run make dev-aegis");
      setProviders([]);
    }
  }, [baseUrl]);

  useEffect(() => {
    void pollDiagnostics();
    const timer = setInterval(() => void pollDiagnostics(), 10_000);
    return () => clearInterval(timer);
  }, [pollDiagnostics]);

  const handleRun = async (overrideMsg?: string) => {
    const prompt = (overrideMsg ?? message).trim();
    if (!prompt || running) return;
    if (overrideMsg !== undefined) setMessage(overrideMsg);

    setRunning(true);
    setPhase("connecting");
    setOutputText("");
    setErrorText(null);
    setProviderUsed(null);
    setTraceId(null);
    setFeedbackSent(null);
    setGuardrail(null);
    setApproval(null);
    setCitations([]);
    setFilteredUnverified([]);
    setFailoverText(null);
    setGraphNodes([]);
    setEvents([]);

    const controller = new AbortController();
    abortRef.current = controller;

    try {
      await streamAgentRun({
        baseUrl,
        message: prompt,
        threadId: `aegis-${stage}`,
        userId: "compliance-lead",
        maxBudgetUsd: 0.05,
        simulateFailure: simulateGeminiOutage ? "gemini" : undefined,
        extraBody: { stage, runtime },
        signal: controller.signal,
        onFrame: (frame) => {
          setEvents((prev) => [...prev, frame]);
          const d = frame.data;
          if (frame.event === "status" && typeof d.phase === "string") {
            setPhase(d.phase);
            if (typeof d.trace_id === "string") setTraceId(d.trace_id);
          } else if (frame.event === "provider_failover") {
            setFailoverText(`${d.from_provider} ✕ (${d.reason}) → ${d.to_provider} ✓`);
          } else if (frame.event === "guardrail") {
            setGuardrail(d as unknown as GuardrailInfo);
          } else if (frame.event === "sources") {
            setCitations((d.citations as CitationItem[] | undefined) || []);
            setFilteredUnverified((d.filtered_unverified_ids as string[] | undefined) || []);
          } else if (frame.event === "approval_required") {
            setApproval(d as unknown as ApprovalInfo);
          } else if (frame.event === "token" && typeof d.text === "string") {
            setOutputText((prev) => prev + d.text);
          } else if (frame.event === "done") {
            setPhase("done");
            if (typeof d.provider_used === "string") setProviderUsed(d.provider_used);
            if (typeof d.trace_id === "string") setTraceId(d.trace_id);
            if (Array.isArray(d.nodes_executed)) setGraphNodes(d.nodes_executed as string[]);
          } else if (frame.event === "error") {
            setPhase("error");
            setErrorText(String(d.message || "Error running Aegis."));
          }
        },
      });
    } catch (err) {
      if ((err as Error).name !== "AbortError") {
        setPhase("error");
        setErrorText(`Request failed: ${(err as Error).message}. Make sure the backend is running (make dev-aegis).`);
      }
    } finally {
      setRunning(false);
      abortRef.current = null;
      void pollDiagnostics();
    }
  };

  const handleRunBenchmark = async () => {
    setBenchmarking(true);
    setErrorText(null);
    try {
      const res = await fetch(`${cleanBase}/benchmark/stages`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ runtime }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      setBenchmark((await res.json()) as BenchmarkReport);
    } catch (err) {
      setErrorText(`Benchmark failed: ${(err as Error).message}. Start backend with make dev-aegis.`);
    } finally {
      setBenchmarking(false);
      void pollDiagnostics();
    }
  };

  const handleDecision = async (decision: "approve" | "reject") => {
    if (!approval) return;
    const res = await fetch(`${cleanBase}/approvals/${approval.approval_id}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ decision, reviewer: "ciso@enterprise.io" }),
    });
    if (res.ok) setApproval((await res.json()) as ApprovalInfo);
  };

  const handleFeedback = async (score: 1 | -1) => {
    if (!traceId) return;
    const res = await fetch(`${cleanBase}/feedback`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ trace_id: traceId, score, comment: `Evaluated on ${runtime}/${stage}` }),
    });
    if (res.ok) setFeedbackSent(score === 1 ? "Recorded 👍 on trace." : "Recorded 👎 on trace.");
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: "1.5rem" }}>
      {/* Stage + Dual-Runtime Selector Bar */}
      <div className="panel">
        <div className="panel-head">
          <span style={{ display: "inline-flex", alignItems: "center", gap: "0.45rem" }}>
            <GitFork size={14} /> Forkable Maturity Stage &amp; Dual-Runtime Switcher
          </span>
          <div style={{ display: "flex", gap: "0.45rem" }}>
            <button
              type="button"
              className={`btn ${runtime === "google-adk" ? "btn-primary" : ""}`}
              style={{ padding: "0.28rem 0.65rem" }}
              onClick={() => setRuntime("google-adk")}
            >
              Google ADK
            </button>
            <button
              type="button"
              className={`btn ${runtime === "langgraph" ? "btn-primary" : ""}`}
              style={{ padding: "0.28rem 0.65rem" }}
              onClick={() => setRuntime("langgraph")}
            >
              LangGraph Deep Agent
            </button>
          </div>
        </div>
        <div className="panel-body" style={{ display: "flex", flexDirection: "column", gap: "0.9rem" }}>
          <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(195px, 1fr))", gap: "0.6rem" }}>
            {STAGES.map((s) => {
              const active = s.stage_id === stage;
              return (
                <button
                  key={s.stage_id}
                  type="button"
                  onClick={() => setStage(s.stage_id)}
                  style={{
                    textAlign: "left",
                    padding: "0.75rem",
                    borderRadius: "6px",
                    border: active ? "1px solid var(--accent)" : "1px solid var(--edge)",
                    background: active ? "var(--accent-soft)" : "var(--bg)",
                    color: "var(--ink)",
                    cursor: "pointer",
                  }}
                >
                  <div className="mono" style={{ fontSize: "0.76rem", fontWeight: 700, color: active ? "var(--accent)" : "var(--ink)" }}>
                    {s.label}
                  </div>
                  <div style={{ fontSize: "0.78rem", color: "var(--ink-soft)", marginTop: "0.3rem" }}>
                    {s.tagline}
                  </div>
                </button>
              );
            })}
          </div>
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: "0.75rem" }}>
            <div className="mono" style={{ fontSize: "0.74rem", color: "var(--ink-soft)" }}>
              Forkable spec: <code>{currentStage.fork_file}</code> · Pillars:{" "}
              {currentStage.framework_pillars.join(" · ")}
            </div>
            <button
              type="button"
              className="btn btn-primary"
              onClick={() => void handleRunBenchmark()}
              disabled={benchmarking}
            >
              <BarChart3 size={14} />{" "}
              {benchmarking ? "Running 4-Stage Simulation…" : `Compare All 4 Stages (${runtime})`}
            </button>
          </div>
        </div>
      </div>

      {/* 4-Stage Prototype -> Production Benchmark Comparison */}
      {benchmark && (
        <div className="panel" style={{ borderColor: "var(--accent-border)" }}>
          <div className="panel-head">
            <span>4-Stage Prototype → Production Simulation Benchmark ({benchmark.runtime})</span>
            <span>{benchmark.scenario_count} scenarios / stage</span>
          </div>
          <div className="panel-body">
            <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(210px, 1fr))", gap: "0.75rem" }}>
              {benchmark.stages.map((st) => (
                <div
                  key={st.stage_id}
                  style={{
                    padding: "0.85rem",
                    borderRadius: "6px",
                    border: st.passed === st.total ? "1px solid var(--accent-border)" : "1px solid var(--edge)",
                    background: st.passed === st.total ? "var(--accent-soft)" : "var(--bg)",
                  }}
                >
                  <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
                    <strong className="mono" style={{ fontSize: "0.8rem" }}>{st.label}</strong>
                    <span className={`badge ${st.passed === st.total ? "badge-accent" : "badge-amber"}`}>
                      {st.passed}/{st.total} ({Math.round(st.pass_rate * 100)}%)
                    </span>
                  </div>
                  <div className="mono" style={{ fontSize: "0.7rem", color: "var(--ink-dim)", margin: "0.35rem 0 0.55rem" }}>
                    total latency: {st.total_latency_ms.toFixed(0)}ms
                  </div>
                  <div style={{ display: "flex", flexDirection: "column", gap: "0.25rem", fontSize: "0.74rem" }} className="mono">
                    {st.scenarios.map((sc) => (
                      <div key={sc.scenario_id} style={{ display: "flex", justifyContent: "space-between" }}>
                        <span style={{ color: "var(--ink-soft)" }}>{sc.category}</span>
                        <span style={{ color: sc.passed ? "var(--accent)" : "var(--danger)", fontWeight: 700 }}>
                          {sc.passed ? "PASS" : "FAIL"}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Main Console + Diagnostics Grid */}
      <div className="play-grid">
        <div style={{ display: "flex", flexDirection: "column", gap: "1.25rem" }}>
          <div className="panel">
            <div className="panel-head">
              <span>Audit Console · {runtime} · {stage}</span>
              <span className={`badge ${phase === "error" ? "badge-danger" : phase === "done" ? "badge-accent" : ""}`}>
                {phase}
              </span>
            </div>
            <div className="panel-body" style={{ display: "flex", flexDirection: "column", gap: "0.9rem" }}>
              <label
                style={{
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  padding: "0.6rem 0.85rem",
                  borderRadius: "6px",
                  border: simulateGeminiOutage ? "1px solid var(--amber-border)" : "1px solid var(--edge)",
                  background: simulateGeminiOutage ? "var(--amber-soft)" : "var(--surface-elevated)",
                  cursor: "pointer",
                }}
              >
                <span style={{ display: "flex", alignItems: "center", gap: "0.5rem", fontSize: "0.86rem" }}>
                  <ShieldAlert size={16} style={{ color: "var(--amber)" }} />
                  <strong>Simulate Primary Gemini Outage</strong>{" "}
                  <span className="mono" style={{ fontSize: "0.72rem", color: "var(--ink-soft)" }}>
                    (fails on Stages 01–02; auto-recovers on Stages 03–04)
                  </span>
                </span>
                <input
                  type="checkbox"
                  checked={simulateGeminiOutage}
                  onChange={(e) => setSimulateGeminiOutage(e.target.checked)}
                />
              </label>

              <div className="prompt-chips">
                {(blueprint.starterPrompts || []).map((p) => (
                  <button key={p} type="button" className="prompt-chip" onClick={() => void handleRun(p)} disabled={running}>
                    ▸ {p}
                  </button>
                ))}
              </div>

              <textarea
                className="textarea"
                value={message}
                onChange={(e) => setMessage(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey) {
                    e.preventDefault();
                    void handleRun();
                  }
                }}
                placeholder="Ask Aegis to audit an SOP against GDPR, EU AI Act, PCI-DSS 4.0, HIPAA, or SOC 2..."
              />

              <div style={{ display: "flex", justifyContent: "flex-end", gap: "0.5rem" }}>
                {running && (
                  <button type="button" className="btn" onClick={() => abortRef.current?.abort()}>
                    <Square size={13} /> Stop
                  </button>
                )}
                <button type="button" className="btn btn-primary" onClick={() => void handleRun()} disabled={running || !message.trim()}>
                  <Send size={13} /> {running ? "Auditing…" : "Run Audit"}
                </button>
              </div>
            </div>
          </div>

          {guardrail && (
            <div className="panel" style={{ borderColor: guardrail.allowed ? "var(--accent-border)" : "var(--danger)", background: guardrail.allowed ? "var(--accent-soft)" : "var(--danger-soft)" }}>
              <div className="panel-body" style={{ display: "flex", alignItems: "center", gap: "0.65rem", fontSize: "0.88rem" }}>
                {guardrail.allowed ? <ShieldCheck size={18} style={{ color: "var(--accent)" }} /> : <ShieldAlert size={18} style={{ color: "var(--danger)" }} />}
                <div>
                  <strong>Guardrail ({guardrail.rule}):</strong> {guardrail.reason}
                </div>
              </div>
            </div>
          )}

          {failoverText && (
            <div className="panel" style={{ borderColor: "var(--amber-border)", background: "var(--amber-soft)" }}>
              <div className="panel-body" style={{ display: "flex", alignItems: "center", gap: "0.65rem", fontSize: "0.88rem" }}>
                <AlertTriangle size={18} style={{ color: "var(--amber)" }} />
                <div>
                  <strong>Failover Triggered:</strong> <span className="mono">{failoverText}</span>
                </div>
              </div>
            </div>
          )}

          {approval && (
            <div className="panel" style={{ borderColor: "var(--amber-border)" }}>
              <div className="panel-head">
                <span>Jira MCP Remediation Approval · {approval.approval_id}</span>
                <span className={`badge ${approval.status === "approved_executed" ? "badge-accent" : approval.status === "rejected" ? "badge-danger" : "badge-amber"}`}>
                  {approval.status}
                </span>
              </div>
              <div className="panel-body" style={{ display: "flex", flexDirection: "column", gap: "0.55rem", fontSize: "0.88rem" }}>
                <div>
                  <strong>{approval.title}</strong> ({approval.sop_id} vs {approval.clause_id} · {approval.severity.toUpperCase()})
                </div>
                <div style={{ color: "var(--ink-soft)" }}>{approval.policy_note}</div>
                {approval.jira_ticket_key && (
                  <div className="mono" style={{ color: "var(--accent)", fontSize: "0.8rem" }}>
                    Filed Jira Ticket: <strong>{approval.jira_ticket_key}</strong>
                  </div>
                )}
                {approval.status === "pending_approval" && (
                  <div style={{ display: "flex", gap: "0.55rem", marginTop: "0.2rem" }}>
                    <button type="button" className="btn btn-primary" onClick={() => void handleDecision("approve")}>
                      <CheckCircle2 size={14} /> Approve &amp; File Jira Ticket
                    </button>
                    <button type="button" className="btn" onClick={() => void handleDecision("reject")}>
                      <XCircle size={14} /> Reject
                    </button>
                  </div>
                )}
              </div>
            </div>
          )}

          <div className="panel">
            <div className="panel-head">
              <span>Audit Finding Stream</span>
              <div style={{ display: "flex", gap: "0.45rem" }}>
                {providerUsed && <span className="badge badge-accent">{providerUsed}</span>}
                {graphNodes.length > 0 && <span className="badge">graph: {graphNodes.join("→")}</span>}
              </div>
            </div>
            <div className="panel-body">
              {errorText && (
                <div style={{ padding: "0.75rem", borderRadius: "6px", background: "var(--danger-soft)", color: "var(--danger)", fontSize: "0.88rem", marginBottom: "0.75rem" }}>
                  {errorText}
                </div>
              )}
              {outputText ? (
                <div style={{ whiteSpace: "pre-wrap", fontSize: "0.94rem", lineHeight: 1.65 }}>{outputText}</div>
              ) : (
                !errorText && <div className="mono" style={{ fontSize: "0.8rem", color: "var(--ink-dim)" }}>Select a stage &amp; runtime above, then run an audit or benchmark.</div>
              )}
              {traceId && (
                <div style={{ marginTop: "0.9rem", paddingTop: "0.75rem", borderTop: "1px solid var(--edge)", display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: "0.5rem" }}>
                  <a href={`${cleanBase}/traces/${traceId}`} target="_blank" rel="noreferrer" className="mono" style={{ fontSize: "0.74rem", color: "var(--accent)" }}>
                    OTel/LangSmith trace: {traceId.slice(0, 16)}… ↗
                  </a>
                  <div style={{ display: "flex", alignItems: "center", gap: "0.45rem" }}>
                    <button type="button" className="btn" onClick={() => void handleFeedback(1)}><ThumbsUp size={13} /> Good</button>
                    <button type="button" className="btn" onClick={() => void handleFeedback(-1)}><ThumbsDown size={13} /> Bad</button>
                    {feedbackSent && <span className="mono" style={{ fontSize: "0.72rem", color: "var(--ink-soft)" }}>{feedbackSent}</span>}
                  </div>
                </div>
              )}
            </div>
          </div>

          {citations.length > 0 && (
            <div className="panel">
              <div className="panel-head">
                <span>Cited SOPs, Regulations &amp; Live Advisories ({citations.length})</span>
                {filteredUnverified.length > 0 && (
                  <span className="badge badge-amber">
                    filtered {filteredUnverified.length} untrusted source(s)
                  </span>
                )}
              </div>
              <div className="panel-body" style={{ display: "flex", flexDirection: "column", gap: "0.65rem" }}>
                {citations.map((cit, i) => (
                  <div key={`${cit.doc_id}-${i}`} style={{ padding: "0.7rem", border: "1px solid var(--edge)", borderRadius: "6px", background: "var(--bg)" }}>
                    <div style={{ display: "flex", justifyContent: "space-between", gap: "0.5rem", flexWrap: "wrap", marginBottom: "0.3rem" }}>
                      <strong className="mono" style={{ fontSize: "0.76rem", color: "var(--accent)" }}>
                        {cit.doc_id} · {cit.title}
                      </strong>
                      <div style={{ display: "flex", gap: "0.35rem" }}>
                        {cit.reliability_tier && <span className="badge badge-accent">{cit.reliability_tier}</span>}
                        <span className="badge">{cit.effective_date}</span>
                      </div>
                    </div>
                    <div style={{ fontSize: "0.85rem", color: "var(--ink-soft)" }}>{cit.quote}</div>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>

        {/* Right Diagnostics Sidebar */}
        <div style={{ display: "flex", flexDirection: "column", gap: "1.25rem" }}>
          <div className="panel">
            <div className="panel-head">
              <span style={{ display: "inline-flex", alignItems: "center", gap: "0.4rem" }}>
                <Activity size={13} /> Aegis Diagnostics (:8021)
              </span>
              <span className={`badge ${healthStatus === "ok" ? "badge-accent" : "badge-danger"}`}>{healthStatus}</span>
            </div>
            <div className="panel-body" style={{ display: "flex", flexDirection: "column", gap: "0.65rem" }}>
              <input className="input mono" value={baseUrl} onChange={(e) => setBaseUrl(e.target.value)} />
              <div className="mono" style={{ fontSize: "0.74rem", color: "var(--ink-soft)" }}>
                <strong>/readyz:</strong> {readyStatus}
              </div>
              {providers.map((p) => (
                <div key={p.name} className="mono" style={{ display: "flex", justifyContent: "space-between", padding: "0.4rem 0.6rem", border: "1px solid var(--edge)", borderRadius: "4px", background: "var(--bg)", fontSize: "0.75rem" }}>
                  <span><strong>{p.name}</strong> ({p.tier})</span>
                  <span className={`badge ${p.state === "closed" ? "badge-accent" : "badge-danger"}`}>{p.state}</span>
                </div>
              ))}
              <div style={{ display: "flex", gap: "0.45rem", flexWrap: "wrap" }}>
                <button type="button" className="btn" onClick={() => void pollDiagnostics()}><RefreshCw size={12} /> Poll</button>
                <a href={`${cleanBase}/sops`} target="_blank" rel="noreferrer" className="btn">/sops <ExternalLink size={12} /></a>
                <a href={`${cleanBase}/frameworks`} target="_blank" rel="noreferrer" className="btn">/frameworks <ExternalLink size={12} /></a>
                <a href={`${cleanBase}/docs`} target="_blank" rel="noreferrer" className="btn">/docs <ExternalLink size={12} /></a>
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
                <div className="mono" style={{ fontSize: "0.75rem", color: "var(--ink-dim)" }}>Awaiting first audit event…</div>
              ) : (
                <div className="event-log">
                  {events.map((ev, i) => (
                    <div key={i} className="event-row">
                      <strong style={{ color: ev.event === "provider_failover" || ev.event === "approval_required" ? "var(--amber)" : ev.event === "error" ? "var(--danger)" : "var(--accent)" }}>
                        {ev.event}
                      </strong>
                      <div style={{ color: "var(--ink-soft)" }}>{JSON.stringify(ev.data)}</div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
