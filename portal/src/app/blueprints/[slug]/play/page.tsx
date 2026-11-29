import Link from "next/link";
import { notFound } from "next/navigation";
import { ArrowLeft, BookOpen } from "lucide-react";
import { PlayClient } from "@/app/recipes/[slug]/play/PlayClient";
import { AegisPlayClient } from "./AegisPlayClient";
import {
  type RecipeItem,
  getBlueprintBySlug,
  getDefaultBackendUrl,
  getPortalContent,
} from "@/lib/content";

export function generateStaticParams() {
  return getPortalContent().blueprints.map((b) => ({ slug: b.slug }));
}

export default async function BlueprintPlayPage({
  params,
}: {
  params: Promise<{ slug: string }>;
}) {
  const { slug } = await params;
  const bp = getBlueprintBySlug(slug);
  if (!bp) notFound();

  const port = bp.port || 8020;
  const isAegis = bp.slug === "aegis-compliance-auditor";

  const pseudoRecipe: RecipeItem = {
    number: "BP",
    slug: bp.slug,
    pillar: bp.domain,
    title: bp.title,
    summary: bp.summary,
    difficulty: "advanced",
    status: "live",
    phase: bp.phase,
    readMinutes: 15,
    runMinutes: bp.runMinutes,
    port,
    stack: bp.stack,
    models: {
      primary: "gemini-2.5-pro",
      fallbacks: ["anthropic/claude-sonnet-4-5", "openai/gpt-4o-mini", "ollama_chat/llama3.2"],
    },
    starterPrompts: bp.starterPrompts || [],
    capabilities: bp.integrations,
    directory: bp.directory || null,
    markdown: bp.markdown || "",
  };

  return (
    <div className="container" style={{ paddingTop: "2rem" }}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: "1rem", marginBottom: "1.25rem" }}>
        <div style={{ display: "flex", alignItems: "center", gap: "0.75rem", flexWrap: "wrap" }}>
          <Link href="/" className="btn">
            <ArrowLeft size={14} /> Catalog
          </Link>
          <Link href={`/blueprints/${bp.slug}`} className="btn">
            <BookOpen size={14} /> Architecture Guide
          </Link>
        </div>
        <span className="badge badge-accent">
          <span className="phosphor-dot" aria-hidden="true" />
          {isAegis ? "Dual-Runtime Prototype → Production Workbench" : "Flagship Blueprint Command Center"} · :{port}
        </span>
      </div>

      <div style={{ marginBottom: "1.5rem" }}>
        <h1 style={{ margin: 0, fontSize: "1.9rem", letterSpacing: "-0.02em" }}>{bp.title}</h1>
        <p style={{ margin: "0.35rem 0 0", color: "var(--ink-soft)" }}>{bp.summary}</p>
      </div>

      {isAegis ? (
        <AegisPlayClient blueprint={bp} defaultBaseUrl={`http://localhost:${port}`} />
      ) : (
        <PlayClient
          recipe={pseudoRecipe}
          defaultBaseUrl={getDefaultBackendUrl({ number: "BP", port })}
        />
      )}
    </div>
  );
}
