import Link from "next/link";
import { notFound } from "next/navigation";
import { ArrowLeft, Play } from "lucide-react";
import { MarkdownView } from "@/components/MarkdownView";
import { getPortalContent, getRecipeBySlug } from "@/lib/content";

export function generateStaticParams() {
  return getPortalContent().recipes.map((r) => ({ slug: r.slug }));
}

export default async function RecipePage({
  params,
}: {
  params: Promise<{ slug: string }>;
}) {
  const { slug } = await params;
  const recipe = getRecipeBySlug(slug);
  if (!recipe) {
    notFound();
  }

  const allRecipes = getPortalContent().recipes;

  return (
    <div className="container" style={{ paddingTop: "2.25rem" }}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: "1rem", marginBottom: "1.5rem" }}>
        <Link href="/" className="btn">
          <ArrowLeft size={14} /> All Recipes
        </Link>
        {recipe.status === "live" ? (
          <Link href={`/recipes/${recipe.slug}/play`} className="btn btn-primary">
            <Play size={14} /> Open Live /play Console
          </Link>
        ) : (
          <span className="badge badge-amber">Planned · Phase {recipe.phase}</span>
        )}
      </div>

      <div className="panel" style={{ marginBottom: "1.75rem" }}>
        <div className="panel-head">
          <span>
            Recipe {recipe.number} · {recipe.pillar}
          </span>
          <span>
            {recipe.difficulty} · {recipe.readMinutes} min read · port :{recipe.port}
          </span>
        </div>
        <div className="panel-body">
          <div style={{ display: "flex", flexWrap: "wrap", gap: "0.45rem", marginBottom: "0.9rem" }}>
            {allRecipes.map((item) => {
              const active = item.slug === recipe.slug;
              return (
                <Link
                  key={item.slug}
                  href={`/recipes/${item.slug}`}
                  className={`badge ${active ? "badge-accent" : item.status === "planned" ? "badge-amber" : ""}`}
                >
                  {item.number} {item.pillar}
                </Link>
              );
            })}
          </div>
          <div className="mono" style={{ fontSize: "0.78rem", color: "var(--ink-soft)" }}>
            <strong>Primary:</strong> {recipe.models.primary} &nbsp;|&nbsp;{" "}
            <strong>Fallbacks:</strong> {recipe.models.fallbacks.join(" → ")}
          </div>
        </div>
      </div>

      <article className="panel">
        <div className="panel-body" style={{ padding: "1.75rem 2rem" }}>
          <MarkdownView content={recipe.markdown} />
        </div>
      </article>
    </div>
  );
}
