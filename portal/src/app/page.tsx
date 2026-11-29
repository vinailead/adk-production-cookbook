import Link from "next/link";
import { ArrowUpRight, Play, ShieldCheck, Layers, Cpu, Terminal } from "lucide-react";
import { getPortalContent } from "@/lib/content";

export default function HomePage() {
  const { stats, recipes, blueprints } = getPortalContent();
  const liveRecipes = recipes.filter((r) => r.status === "live");
  const plannedRecipes = recipes.filter((r) => r.status === "planned");

  return (
    <div className="container">
      <section className="hero">
        <div>
          <div style={{ display: "flex", alignItems: "center", gap: "0.65rem", flexWrap: "wrap" }}>
            <span className="badge badge-accent">
              <span className="phosphor-dot" aria-hidden="true" />
              Complete Arc Live ({stats.liveRecipes}/{stats.totalRecipes} + {stats.blueprints} Blueprint)
            </span>
            <span className="mono" style={{ fontSize: "0.75rem", color: "var(--ink-soft)" }}>
              GOOGLE ADK · LITELLM FAILOVER · ADLC
            </span>
          </div>
          <h1>
            Production ADK agents,
            <br />
            <span className="hero-accent">resilient by default.</span>
          </h1>
        </div>
        <p className="hero-sub">
          Runnable, observable, multi-provider recipes evolving an enterprise SaaS Support &amp;
          Billing Copilot (<strong>CloudPulse</strong>) from SSE foundation to CI-gated evaluation
          and a unified Command Center blueprint.
        </p>
      </section>

      <div className="stats-strip" role="region" aria-label="Catalog metrics">
        <div className="stat-cell">
          <div className="stat-label">live recipes</div>
          <div className="stat-value">
            {stats.liveRecipes} <span style={{ color: "var(--ink-dim)", fontSize: "1rem" }}>/ {stats.totalRecipes}</span>
          </div>
        </div>
        <div className="stat-cell">
          <div className="stat-label">blueprints</div>
          <div className="stat-value">{stats.blueprints} live</div>
        </div>
        <div className="stat-cell">
          <div className="stat-label">provider chain</div>
          <div className="stat-value">4 tiers</div>
        </div>
        <div className="stat-cell">
          <div className="stat-label">offline mode</div>
          <div className="stat-value">$0 spend</div>
        </div>
      </div>

      <section id="live-recipes">
        <div className="section-head">
          <h2 className="section-title">▸ Live Recipes (Complete 10-Step ADLC Arc)</h2>
          <span className="mono" style={{ fontSize: "0.76rem", color: "var(--ink-dim)" }}>
            01 — {String(stats.liveRecipes).padStart(2, "0")} runnable locally
          </span>
        </div>

        <div className="recipe-grid">
          {liveRecipes.map((recipe) => (
            <article key={recipe.slug} className="recipe-card">
              <span className="card-watermark" aria-hidden="true">
                {recipe.number}
              </span>
              <div className="card-top">
                <span className="mono" style={{ fontSize: "0.74rem", color: "var(--accent)", textTransform: "uppercase", letterSpacing: "0.14em" }}>
                  recipe · {recipe.number} · :{recipe.port}
                </span>
                <span className={`badge ${recipe.difficulty === "beginner" ? "" : "badge-accent"}`}>
                  {recipe.difficulty}
                </span>
              </div>

              <div className="card-body">
                <div className="card-pillar">{recipe.pillar}</div>
                <h3 className="card-title">
                  <Link href={`/recipes/${recipe.slug}`}>{recipe.title}</Link>
                </h3>
                <p className="card-summary">{recipe.summary}</p>
                <div className="stack-list" style={{ marginTop: "1rem" }}>
                  {recipe.stack.map((item) => (
                    <span key={item}>· {item}</span>
                  ))}
                </div>
              </div>

              <div className="card-actions">
                <Link href={`/recipes/${recipe.slug}`} className="btn">
                  Walk-through <ArrowUpRight size={14} />
                </Link>
                <Link href={`/recipes/${recipe.slug}/play`} className="btn btn-primary">
                  <Play size={13} /> Try /play
                </Link>
              </div>
            </article>
          ))}
        </div>
      </section>

      <section id="roadmap" style={{ marginTop: "3.5rem" }}>
        <div className="section-head">
          <h2 className="section-title">▸ Reference Blueprints ({blueprints.length} Live)</h2>
          <span className="mono" style={{ fontSize: "0.76rem", color: "var(--ink-dim)" }}>
            end-to-end deployable reference apps
          </span>
        </div>
        <div style={{ display: "grid", gap: "1.25rem" }}>
        {blueprints.map((bp) => (
          <article key={bp.slug} className="recipe-card">
            <span className="card-watermark" aria-hidden="true">
              ◈
            </span>
            <div className="card-top">
              <span className="mono" style={{ fontSize: "0.74rem", color: "var(--accent)", textTransform: "uppercase", letterSpacing: "0.14em" }}>
                blueprint · {bp.domain} · :{bp.port || 8020}
              </span>
              <span className="badge badge-accent">reference app · live</span>
            </div>
            <div className="card-body">
              <h3 className="card-title">
                <Link href={`/blueprints/${bp.slug}`}>{bp.title}</Link>
              </h3>
              <p className="card-summary" style={{ maxWidth: "74ch" }}>
                {bp.summary}
              </p>
              <div className="stack-list" style={{ marginTop: "1rem" }}>
                {bp.integrations.map((item) => (
                  <span key={item}>· {item}</span>
                ))}
              </div>
            </div>
            <div className="card-actions">
              <Link href={`/blueprints/${bp.slug}`} className="btn">
                Architecture Guide <ArrowUpRight size={14} />
              </Link>
              <Link href={`/blueprints/${bp.slug}/play`} className="btn btn-primary">
                <Play size={13} /> {bp.slug === "aegis-compliance-auditor" ? "Open Prototype → Prod Workbench" : "Launch Command Center"}
              </Link>
            </div>
          </article>
        ))}
        </div>
      </section>

      {plannedRecipes.length > 0 && (
        <section style={{ marginTop: "3.5rem" }}>
          <div className="section-head">
            <h2 className="section-title">▸ Planned Recipes</h2>
          </div>
          <div className="recipe-grid">
            {plannedRecipes.map((recipe) => (
              <article key={recipe.slug} className="recipe-card planned">
                <div className="card-body">
                  <div className="card-pillar">{recipe.pillar}</div>
                  <h3 className="card-title">{recipe.title}</h3>
                  <p className="card-summary">{recipe.summary}</p>
                </div>
              </article>
            ))}
          </div>
        </section>
      )}

      <section style={{ marginTop: "3.5rem" }}>
        <div className="section-head">
          <h2 className="section-title">▸ ADLC Engineering Spine</h2>
          <span className="mono" style={{ fontSize: "0.76rem", color: "var(--ink-dim)" }}>
            shared across every recipe &amp; blueprint
          </span>
        </div>
        <div className="recipe-grid">
          <div className="panel">
            <div className="panel-body" style={{ display: "flex", gap: "0.9rem" }}>
              <Cpu size={20} style={{ color: "var(--accent)", flexShrink: 0, marginTop: "2px" }} />
              <div>
                <div style={{ fontWeight: 700, marginBottom: "0.25rem" }}>
                  Multi-Provider Failover &amp; Circuit Breaker
                </div>
                <p className="card-summary">
                  ADK <code>ResilientLlm</code> cascades Gemini → Claude → OpenAI → Ollama on
                  retriable 429/5xx errors only, failing fast on 400 schema errors and opening
                  circuits on repeated faults.
                </p>
              </div>
            </div>
          </div>
          <div className="panel">
            <div className="panel-body" style={{ display: "flex", gap: "0.9rem" }}>
              <ShieldCheck size={20} style={{ color: "var(--accent)", flexShrink: 0, marginTop: "2px" }} />
              <div>
                <div style={{ fontWeight: 700, marginBottom: "0.25rem" }}>
                  In-Loop BudgetGuard &amp; Security Parity
                </div>
                <p className="card-summary">
                  Every attempt (including billed failed retries) is checked in-loop against USD
                  caps, with recursive output sanitization, secret redaction, rate limits, and
                  privacy-safe SSE errors.
                </p>
              </div>
            </div>
          </div>
          <div className="panel">
            <div className="panel-body" style={{ display: "flex", gap: "0.9rem" }}>
              <Terminal size={20} style={{ color: "var(--accent)", flexShrink: 0, marginTop: "2px" }} />
              <div>
                <div style={{ fontWeight: 700, marginBottom: "0.25rem" }}>
                  CI Release Gate &amp; Live Chaos Verification
                </div>
                <p className="card-summary">
                  Recipe 10 runs 8 synthetic personas across grounding, failover, prompt-injection
                  red-teaming, budget caps, and MCP approval safety on every PR at $0 spend.
                </p>
              </div>
            </div>
          </div>
          <div className="panel">
            <div className="panel-body" style={{ display: "flex", gap: "0.9rem" }}>
              <Layers size={20} style={{ color: "var(--accent)", flexShrink: 0, marginTop: "2px" }} />
              <div>
                <div style={{ fontWeight: 700, marginBottom: "0.25rem" }}>
                  Schema-Validated Docs-as-Code
                </div>
                <p className="card-summary">
                  Every cookbook and blueprint compiles directly from its <code>README.md</code> and
                  JSON manifest into this portal — zero doc drift.
                </p>
              </div>
            </div>
          </div>
        </div>
      </section>
    </div>
  );
}
