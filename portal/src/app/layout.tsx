import type { Metadata } from "next";
import Link from "next/link";
import { ThemeToggle } from "@/components/ThemeToggle";
import "./globals.css";

export const metadata: Metadata = {
  title: "ADK Production Cookbooks — CloudPulse Support & Billing Copilot",
  description:
    "Production-shaped Google ADK agent cookbooks with multi-provider failover, in-loop budget enforcement, ADLC governance, and interactive SSE diagnostics.",
};

const FOUC_SCRIPT = `try{var s=localStorage.getItem("color-scheme");document.querySelector('meta[name="color-scheme"]').content=(s==="light"||s==="dark")?s:"light dark";}catch(e){}`;

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        <meta name="color-scheme" content="light dark" />
        <script dangerouslySetInnerHTML={{ __html: FOUC_SCRIPT }} />
      </head>
      <body>
        <header className="top-nav">
          <div className="container top-nav-inner">
            <Link href="/" className="brand-mark">
              <span className="phosphor-dot" aria-hidden="true" />
              <span>ADK Production Cookbooks</span>
            </Link>
            <div style={{ display: "flex", alignItems: "center", gap: "1.25rem" }}>
              <nav className="nav-links" aria-label="Primary">
                <Link href="/#live-recipes">Recipes</Link>
                <Link href="/#roadmap">Roadmap</Link>
                <Link href="/recipes/foundation-resilient-adk/play">Playground</Link>
              </nav>
              <ThemeToggle />
            </div>
          </div>
        </header>
        <main>{children}</main>
        <footer className="container footer">
          <span>Google ADK + LiteLLM Failover · CloudPulse Support &amp; Billing Copilot</span>
          <span>Local-First ADLC Monorepo · $0 Offline Mock Mode</span>
        </footer>
      </body>
    </html>
  );
}
