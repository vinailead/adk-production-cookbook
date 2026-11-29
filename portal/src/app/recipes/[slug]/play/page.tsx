import Link from "next/link";
import { notFound } from "next/navigation";
import { ArrowLeft, BookOpen } from "lucide-react";
import { getDefaultBackendUrl, getPortalContent, getRecipeBySlug } from "@/lib/content";
import { PlayClient } from "./PlayClient";

export function generateStaticParams() {
  return getPortalContent()
    .recipes.filter((r) => r.status === "live")
    .map((r) => ({ slug: r.slug }));
}

export default async function RecipePlayPage({
  params,
}: {
  params: Promise<{ slug: string }>;
}) {
  const { slug } = await params;
  const recipe = getRecipeBySlug(slug);
  if (!recipe || recipe.status !== "live") {
    notFound();
  }

  return (
    <div className="container" style={{ paddingTop: "2rem" }}>
      <div
        style={{
          display: "flex",
          alignItems: "center",
          justifyContent: "space-between",
          flexWrap: "wrap",
          gap: "1rem",
          marginBottom: "1.25rem",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: "0.75rem", flexWrap: "wrap" }}>
          <Link href="/" className="btn">
            <ArrowLeft size={14} /> Catalog
          </Link>
          <Link href={`/recipes/${recipe.slug}`} className="btn">
            <BookOpen size={14} /> Walkthrough
          </Link>
        </div>
        <span className="badge badge-accent">
          <span className="phosphor-dot" aria-hidden="true" />
          Recipe {recipe.number} · {recipe.pillar} Console
        </span>
      </div>

      <div style={{ marginBottom: "1.5rem" }}>
        <h1 style={{ margin: 0, fontSize: "1.9rem", letterSpacing: "-0.02em" }}>
          {recipe.title}
        </h1>
        <p style={{ margin: "0.35rem 0 0", color: "var(--ink-soft)" }}>{recipe.summary}</p>
      </div>

      <PlayClient recipe={recipe} defaultBaseUrl={getDefaultBackendUrl(recipe)} />
    </div>
  );
}
