# ADR-002: Docs-as-Code Single Source of Truth

- **Status:** Accepted
- **Date:** 2026-11-29

## Context
Documentation portals frequently drift from runnable codebases when recipe walkthroughs are copy-pasted into a separate web frontend.

## Decision
1. Each cookbook owns its `recipe.json` metadata and `README.md` engineering walkthrough.
2. `schemas/recipe.schema.json` defines the strict contract for every recipe.
3. `scripts/validate-recipes.mjs` validates all `recipe.json` files (plus port uniqueness and required README headings).
4. `scripts/build-content.mjs` compiles validated recipes and `catalog/roadmap.json` into `portal/src/generated/content.json`, consumed at build time by the Next.js App Router portal.

## Consequences
- Zero duplicated documentation between GitHub and the web portal.
- CI fails immediately if a recipe omits metadata, collides on ports, or breaks the standard engineering sections.
