import Link from "next/link";
import { notFound } from "next/navigation";
import { ArrowLeft, Play } from "lucide-react";
import { MarkdownView } from "@/components/MarkdownView";
import { getBlueprintBySlug, getPortalContent } from "@/lib/content";

export function generateStaticParams() {
  return getPortalContent().blueprints.map((b) => ({ slug: b.slug }));
}

export default async function BlueprintPage({
  params,
}: {
  params: Promise<{ slug: string }>;
}) {
  const { slug } = await params;
  const bp = getBlueprintBySlug(slug);
  if (!bp) notFound();

  return (
    <div className="container" style={{ paddingTop: "2.25rem" }}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", flexWrap: "wrap", gap: "1rem", marginBottom: "1.5rem" }}>
        <Link href="/" className="btn">
          <ArrowLeft size={14} /> Catalog
        </Link>
        <Link href={`/blueprints/${bp.slug}/play`} className="btn btn-primary">
          <Play size={14} /> Launch Command Center Console
        </Link>
      </div>

      <div className="panel" style={{ marginBottom: "1.75rem" }}>
        <div className="panel-head">
          <span>Reference Blueprint · {bp.domain}</span>
          <span>port :{bp.port || 8020} · {bp.integrations.length} integrations</span>
        </div>
        <div className="panel-body">
          <div className="stack-list">
            {bp.stack.map((s) => (
              <span key={s}>· {s}</span>
            ))}
          </div>
        </div>
      </div>

      <article className="panel">
        <div className="panel-body" style={{ padding: "1.75rem 2rem" }}>
          <MarkdownView content={bp.markdown || bp.summary} />
        </div>
      </article>
    </div>
  );
}
