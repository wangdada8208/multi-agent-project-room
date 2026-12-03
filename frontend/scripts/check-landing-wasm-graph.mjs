#!/usr/bin/env node
import { existsSync, readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const frontendRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const entry = path.join(frontendRoot, "src", "pages", "LandingPage.tsx");
const wasmMarker = "bindings_wasm_bg";

const importPattern = /(?:^|\n)\s*import\s+(?!type\b)(?:[^"';]*?\s+from\s+)?["']([^"']+)["']/g;
const reexportPattern = /(?:^|\n)\s*export\s+(?!type\b)(?:\*|\{[^}]*\})\s+from\s*["']([^"']+)["']/g;

function resolveLocalImport(fromFile, specifier) {
  if (!specifier.startsWith(".")) return null;
  const base = path.resolve(path.dirname(fromFile), specifier);
  const candidates = [
    base,
    `${base}.ts`,
    `${base}.tsx`,
    `${base}.js`,
    `${base}.jsx`,
    path.join(base, "index.ts"),
    path.join(base, "index.tsx"),
  ];
  return candidates.find((candidate) => existsSync(candidate) && /\.[jt]sx?$/.test(candidate)) ?? null;
}

function staticLocalImports(file, source) {
  const specifiers = [];
  for (const pattern of [importPattern, reexportPattern]) {
    pattern.lastIndex = 0;
    for (const match of source.matchAll(pattern)) specifiers.push(match[1]);
  }
  return specifiers
    .map((specifier) => resolveLocalImport(file, specifier))
    .filter((resolved) => resolved !== null);
}

const visited = new Set();
const queue = [[entry, [entry]]];
const offenders = [];

while (queue.length > 0) {
  const [file, chain] = queue.shift();
  if (visited.has(file)) continue;
  visited.add(file);
  const source = readFileSync(file, "utf8");
  if (source.includes(wasmMarker)) offenders.push([...chain, wasmMarker]);
  for (const next of staticLocalImports(file, source)) {
    if (!visited.has(next)) queue.push([next, [...chain, next]]);
  }
}

if (offenders.length > 0) {
  console.error("Landing static import graph reaches XMTP WASM:");
  for (const chain of offenders) {
    console.error(chain.map((part) => path.relative(frontendRoot, part)).join(" -> "));
  }
  process.exit(1);
}

console.log(`OK: ${visited.size} statically reachable landing modules; no ${wasmMarker} edge.`);
