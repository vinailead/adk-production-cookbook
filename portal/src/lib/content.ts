import rawContent from "@/generated/content.json";

export interface RecipeModels {
  primary: string;
  fallbacks: string[];
  embedding?: string;
}

export interface RecipeItem {
  number: string;
  slug: string;
  pillar: string;
  title: string;
  summary: string;
  difficulty: "beginner" | "intermediate" | "advanced";
  status: "live" | "planned";
  phase: number;
  readMinutes: number;
  runMinutes: number;
  port: number;
  stack: string[];
  models: RecipeModels;
  starterPrompts: string[];
  capabilities: string[];
  directory: string | null;
  markdown: string;
}

export interface BlueprintItem {
  slug: string;
  domain: string;
  title: string;
  summary: string;
  status: "live" | "planned";
  phase: number;
  runMinutes: number;
  port?: number;
  stack: string[];
  integrations: string[];
  starterPrompts?: string[];
  directory?: string | null;
  markdown?: string;
}

export interface PortalContent {
  generatedAt: string;
  stats: {
    liveRecipes: number;
    plannedRecipes: number;
    totalRecipes: number;
    blueprints: number;
  };
  recipes: RecipeItem[];
  blueprints: BlueprintItem[];
}

const content = rawContent as unknown as PortalContent;

export function getPortalContent(): PortalContent {
  return content;
}

export function getRecipeBySlug(slug: string): RecipeItem | undefined {
  return content.recipes.find((r) => r.slug === slug);
}

export function getBlueprintBySlug(slug: string): BlueprintItem | undefined {
  return content.blueprints.find((b) => b.slug === slug);
}

export function getDefaultBackendUrl(recipe: { number: string; port: number }): string {
  const envMap: Record<string, string | undefined> = {
    "01": process.env.NEXT_PUBLIC_RECIPE_01_URL,
    "02": process.env.NEXT_PUBLIC_RECIPE_02_URL,
    "03": process.env.NEXT_PUBLIC_RECIPE_03_URL,
    "04": process.env.NEXT_PUBLIC_RECIPE_04_URL,
    "05": process.env.NEXT_PUBLIC_RECIPE_05_URL,
    "06": process.env.NEXT_PUBLIC_RECIPE_06_URL,
    "07": process.env.NEXT_PUBLIC_RECIPE_07_URL,
    "08": process.env.NEXT_PUBLIC_RECIPE_08_URL,
    "09": process.env.NEXT_PUBLIC_RECIPE_09_URL,
    "10": process.env.NEXT_PUBLIC_RECIPE_10_URL,
    "BP": process.env.NEXT_PUBLIC_BLUEPRINT_URL,
  };
  return envMap[recipe.number] || `http://localhost:${recipe.port}`;
}
