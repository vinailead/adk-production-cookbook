#!/usr/bin/env node
import fs from "node:fs";
import path from "node:path";

const [, , numberArg, slugArg, pillarArg] = process.argv;
if (!numberArg || !slugArg || !pillarArg) {
  console.error("Usage: npm run new:cookbook -- <NN> <kebab-slug> <PillarName>");
  process.exit(1);
}

const ROOT = process.cwd();
const templateDir = path.join(ROOT, "cookbooks", "_template");
const targetDir = path.join(ROOT, "cookbooks", `${numberArg}-${slugArg}`);

if (fs.existsSync(targetDir)) {
  console.error(`Target directory already exists: ${targetDir}`);
  process.exit(1);
}

const port = 8000 + Number.parseInt(numberArg, 10);

function copyDir(src, dst) {
  fs.mkdirSync(dst, { recursive: true });
  for (const entry of fs.readdirSync(src, { withFileTypes: true })) {
    const s = path.join(src, entry.name);
    const d = path.join(dst, entry.name);
    if (entry.isDirectory()) {
      copyDir(s, d);
    } else {
      let content = fs.readFileSync(s, "utf8");
      content = content
        .replaceAll("__NUMBER__", numberArg)
        .replaceAll("__SLUG__", slugArg)
        .replaceAll("__PILLAR__", pillarArg)
        .replaceAll("__PORT__", String(port));
      fs.writeFileSync(d, content);
    }
  }
}

copyDir(templateDir, targetDir);
console.log(`Scaffolded new cookbook at cookbooks/${numberArg}-${slugArg} (port ${port})`);
