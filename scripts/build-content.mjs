#!/usr/bin/env node
import fs from "node:fs";
import path from "node:path";

const ROOT = process.cwd();
const COOKBOOKS_DIR = path.join(ROOT, "cookbooks");
const BLUEPRINTS_DIR = path.join(ROOT, "blueprints");
const ROADMAP_PATH = path.join(ROOT, "catalog", "roadmap.json");
const OUT_DIR = path.join(ROOT, "portal", "src", "generated");
const OUT_FILE = path.join(OUT_DIR, "content.json");

const liveRecipes = [];
for (const dir of fs
  .readdirSync(COOKBOOKS_DIR, { withFileTypes: true })
  .filter((d) => d.isDirectory() && !d.name.startsWith("_"))
  .sort((a, b) => a.name.localeCompare(b.name))) {
  const recipeDir = path.join(COOKBOOKS_DIR, dir.name);
  const metaPath = path.join(recipeDir, "recipe.json");
  const readmePath = path.join(recipeDir, "README.md");
  if (!fs.existsSync(metaPath) || !fs.existsSync(readmePath)) continue;

  const meta = JSON.parse(fs.readFileSync(metaPath, "utf8"));
  const markdown = fs.readFileSync(readmePath, "utf8");
  liveRecipes.push({
    ...meta,
    directory: `cookbooks/${dir.name}`,
    markdown,
  });
}

const liveBlueprints = [];
if (fs.existsSync(BLUEPRINTS_DIR)) {
  for (const dir of fs
    .readdirSync(BLUEPRINTS_DIR, { withFileTypes: true })
    .filter((d) => d.isDirectory() && !d.name.startsWith("_"))
    .sort((a, b) => a.name.localeCompare(b.name))) {
    const bpDir = path.join(BLUEPRINTS_DIR, dir.name);
    const metaPath = path.join(bpDir, "blueprint.json");
    const readmePath = path.join(bpDir, "README.md");
    if (!fs.existsSync(metaPath) || !fs.existsSync(readmePath)) continue;
    const meta = JSON.parse(fs.readFileSync(metaPath, "utf8"));
    const markdown = fs.readFileSync(readmePath, "utf8");
    liveBlueprints.push({
      ...meta,
      directory: `blueprints/${dir.name}`,
      markdown,
    });
  }
}

const roadmap = fs.existsSync(ROADMAP_PATH)
  ? JSON.parse(fs.readFileSync(ROADMAP_PATH, "utf8"))
  : { plannedRecipes: [], blueprints: [] };

const allRecipes = [
  ...liveRecipes,
  ...(roadmap.plannedRecipes || []).map((r) => ({
    ...r,
    directory: null,
    markdown: `# ${r.title}\n\n> **Status:** Planned for Phase ${r.phase}.\n\n${r.summary}\n`,
  })),
].sort((a, b) => a.number.localeCompare(b.number));

const allBlueprints = [...liveBlueprints, ...(roadmap.blueprints || [])];

fs.mkdirSync(OUT_DIR, { recursive: true });
fs.writeFileSync(
  OUT_FILE,
  JSON.stringify(
    {
      generatedAt: new Date().toISOString(),
      stats: {
        liveRecipes: liveRecipes.length,
        plannedRecipes: (roadmap.plannedRecipes || []).length,
        totalRecipes: allRecipes.length,
        blueprints: allBlueprints.length,
      },
      recipes: allRecipes,
      blueprints: allBlueprints,
    },
    null,
    2
  ) + "\n"
);

console.log(
  `Built portal content: ${liveRecipes.length} live recipes, ${(roadmap.plannedRecipes || []).length} planned recipes, ${allBlueprints.length} live blueprint(s) -> ${path.relative(ROOT, OUT_FILE)}`
);
