#!/usr/bin/env node
import fs from "node:fs";
import path from "node:path";

const ROOT = process.cwd();
const COOKBOOKS_DIR = path.join(ROOT, "cookbooks");
const ROADMAP_PATH = path.join(ROOT, "catalog", "roadmap.json");

const REQUIRED_RECIPE_FIELDS = [
  "number",
  "slug",
  "pillar",
  "title",
  "summary",
  "difficulty",
  "status",
  "readMinutes",
  "runMinutes",
  "port",
  "stack",
  "models",
  "starterPrompts",
  "capabilities",
];

const VALID_DIFFICULTIES = new Set(["beginner", "intermediate", "advanced"]);
const VALID_STATUSES = new Set(["live", "planned"]);
const REQUIRED_README_HEADINGS = [
  "## What you'll build",
  "## Prerequisites",
  "## Run it",
  "## Design decisions",
  "## Failure modes",
  "## Test it",
];

let errors = 0;
function fail(msg) {
  console.error(`ERROR: ${msg}`);
  errors += 1;
}

function validateRecipeObject(recipe, sourceLabel) {
  for (const field of REQUIRED_RECIPE_FIELDS) {
    if (recipe[field] === undefined || recipe[field] === null) {
      fail(`${sourceLabel}: missing required field '${field}'`);
    }
  }
  if (!/^[0-9]{2}$/.test(String(recipe.number || ""))) {
    fail(`${sourceLabel}: 'number' must be two digits (e.g. '01')`);
  }
  if (!/^[a-z0-9-]+$/.test(String(recipe.slug || ""))) {
    fail(`${sourceLabel}: 'slug' must be kebab-case lowercase`);
  }
  if (!VALID_DIFFICULTIES.has(recipe.difficulty)) {
    fail(`${sourceLabel}: invalid difficulty '${recipe.difficulty}'`);
  }
  if (!VALID_STATUSES.has(recipe.status)) {
    fail(`${sourceLabel}: invalid status '${recipe.status}'`);
  }
  if (typeof recipe.port !== "number" || recipe.port < 8000 || recipe.port > 9000) {
    fail(`${sourceLabel}: 'port' must be integer in 8000..9000`);
  }
  if (!Array.isArray(recipe.stack) || recipe.stack.length === 0) {
    fail(`${sourceLabel}: 'stack' must be a non-empty array`);
  }
  if (!recipe.models || typeof recipe.models.primary !== "string" || !Array.isArray(recipe.models.fallbacks)) {
    fail(`${sourceLabel}: 'models' must contain string 'primary' and array 'fallbacks'`);
  }
  if (!Array.isArray(recipe.starterPrompts) || recipe.starterPrompts.length === 0) {
    fail(`${sourceLabel}: 'starterPrompts' must be a non-empty array`);
  }
  if (!Array.isArray(recipe.capabilities) || recipe.capabilities.length === 0) {
    fail(`${sourceLabel}: 'capabilities' must be a non-empty array`);
  }
}

const seenPorts = new Map();
const seenSlugs = new Map();
const seenNumbers = new Map();

function checkUniqueness(recipe, sourceLabel) {
  if (seenPorts.has(recipe.port)) {
    fail(`${sourceLabel}: duplicate port ${recipe.port} (already used by ${seenPorts.get(recipe.port)})`);
  } else {
    seenPorts.set(recipe.port, sourceLabel);
  }
  if (seenSlugs.has(recipe.slug)) {
    fail(`${sourceLabel}: duplicate slug '${recipe.slug}' (already used by ${seenSlugs.get(recipe.slug)})`);
  } else {
    seenSlugs.set(recipe.slug, sourceLabel);
  }
  if (seenNumbers.has(recipe.number)) {
    fail(`${sourceLabel}: duplicate number '${recipe.number}' (already used by ${seenNumbers.get(recipe.number)})`);
  } else {
    seenNumbers.set(recipe.number, sourceLabel);
  }
}

if (!fs.existsSync(COOKBOOKS_DIR)) {
  fail("cookbooks/ directory not found");
} else {
  const entries = fs
    .readdirSync(COOKBOOKS_DIR, { withFileTypes: true })
    .filter((d) => d.isDirectory() && !d.name.startsWith("_"))
    .sort((a, b) => a.name.localeCompare(b.name));

  for (const dir of entries) {
    const recipeDir = path.join(COOKBOOKS_DIR, dir.name);
    const metaPath = path.join(recipeDir, "recipe.json");
    const readmePath = path.join(recipeDir, "README.md");

    if (!fs.existsSync(metaPath)) {
      fail(`cookbooks/${dir.name}: missing recipe.json`);
      continue;
    }
    let recipe;
    try {
      recipe = JSON.parse(fs.readFileSync(metaPath, "utf8"));
    } catch (err) {
      fail(`cookbooks/${dir.name}/recipe.json: invalid JSON (${err.message})`);
      continue;
    }

    validateRecipeObject(recipe, `cookbooks/${dir.name}/recipe.json`);
    checkUniqueness(recipe, `cookbooks/${dir.name}`);

    if (!fs.existsSync(readmePath)) {
      fail(`cookbooks/${dir.name}: missing README.md`);
    } else {
      const readme = fs.readFileSync(readmePath, "utf8");
      for (const heading of REQUIRED_README_HEADINGS) {
        if (!readme.includes(heading)) {
          fail(`cookbooks/${dir.name}/README.md: missing required section '${heading}'`);
        }
      }
    }

    for (const requiredFile of ["Makefile", "Dockerfile", ".env.example", "pyproject.toml"]) {
      if (!fs.existsSync(path.join(recipeDir, requiredFile))) {
        fail(`cookbooks/${dir.name}: missing required production file '${requiredFile}'`);
      }
    }
  }
}

if (fs.existsSync(ROADMAP_PATH)) {
  const roadmap = JSON.parse(fs.readFileSync(ROADMAP_PATH, "utf8"));
  for (const planned of roadmap.plannedRecipes || []) {
    validateRecipeObject(planned, `catalog/roadmap.json[${planned.slug}]`);
    checkUniqueness(planned, `catalog/roadmap.json[${planned.slug}]`);
    if (planned.status !== "planned") {
      fail(`catalog/roadmap.json[${planned.slug}]: roadmap entries must have status='planned'`);
    }
  }
}

if (errors > 0) {
  console.error(`\nValidation failed with ${errors} error(s).`);
  process.exit(1);
}

console.log(
  `Validated ${seenNumbers.size} recipes (${Array.from(seenNumbers.keys()).sort().join(", ")}) cleanly with 0 errors.`
);
