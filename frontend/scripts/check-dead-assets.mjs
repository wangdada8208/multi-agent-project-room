#!/usr/bin/env node
import assert from "node:assert/strict";
import {
  existsSync,
  mkdirSync,
  mkdtempSync,
  readdirSync,
  readFileSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const SOURCE_EXTENSIONS = new Set([".ts", ".tsx", ".js", ".jsx", ".mts", ".cts", ".css", ".html", ".json"]);

function toPosix(filePath) {
  return filePath.split(path.sep).join("/");
}

function walkFiles(root) {
  if (!existsSync(root)) return [];
  const files = [];
  const pending = [root];
  while (pending.length > 0) {
    const directory = pending.pop();
    const entries = readdirSync(directory, { withFileTypes: true })
      .sort((left, right) => left.name.localeCompare(right.name));
    for (const entry of entries) {
      const filePath = path.join(directory, entry.name);
      if (entry.isDirectory()) pending.push(filePath);
      else if (entry.isFile()) files.push(filePath);
    }
  }
  return files.sort();
}

function isInside(root, candidate) {
  const relative = path.relative(root, candidate);
  return relative === "" || (!relative.startsWith("..") && !path.isAbsolute(relative));
}

function extractStringLiterals(source) {
  const literals = [];
  const patterns = [
    /"((?:\\.|[^"\\\r\n])*)"/g,
    /'((?:\\.|[^'\\\r\n])*)'/g,
    /`((?:\\.|[^`\\])*)`/g,
    /url\(\s*(?!["'])([^)\s]+)\s*\)/g,
  ];
  for (const pattern of patterns) {
    for (const match of source.matchAll(pattern)) literals.push(match[1]);
  }
  return literals;
}

function normalizeSpecifier(rawSpecifier) {
  let specifier = rawSpecifier.trim().replace(/^!/, "");
  if (!specifier || /^(?:[a-z][a-z0-9+.-]*:|\/\/)/i.test(specifier)) return null;
  const suffixStart = specifier.search(/[?#]/);
  if (suffixStart !== -1) specifier = specifier.slice(0, suffixStart);
  if (!specifier) return null;
  try {
    specifier = decodeURIComponent(specifier);
  } catch {
    return null;
  }
  return specifier;
}

function resolveAssetCandidate(specifier, importer, frontendRoot, assetsRoot) {
  let candidate;
  if (specifier.startsWith("/src/")) {
    candidate = path.resolve(frontendRoot, specifier.slice(1));
  } else if (specifier.startsWith("src/")) {
    candidate = path.resolve(frontendRoot, specifier);
  } else if (specifier.startsWith("@/")) {
    candidate = path.resolve(frontendRoot, "src", specifier.slice(2));
  } else if (specifier.startsWith(".")) {
    candidate = path.resolve(path.dirname(importer), specifier);
  } else if (specifier.startsWith("assets/") && [".css", ".html"].includes(path.extname(importer))) {
    candidate = path.resolve(path.dirname(importer), specifier);
  } else {
    return null;
  }
  return isInside(assetsRoot, candidate) ? path.normalize(candidate) : null;
}

function markCandidate(candidate, assetIndex, referenced) {
  if (assetIndex.has(candidate)) {
    referenced.add(candidate);
    return true;
  }
  let marked = false;
  const directoryPrefix = candidate.endsWith(path.sep) ? candidate : `${candidate}${path.sep}`;
  for (const assetPath of assetIndex.keys()) {
    if (assetPath.startsWith(directoryPrefix)) {
      referenced.add(assetPath);
      marked = true;
    }
  }
  return marked;
}

function markSpecifier(rawSpecifier, importer, frontendRoot, assetsRoot, assetIndex, referenced) {
  const specifier = normalizeSpecifier(rawSpecifier);
  if (!specifier) return;

  const wildcardAt = specifier.indexOf("*");
  const interpolationAt = specifier.indexOf("${");
  const dynamicAt = [wildcardAt, interpolationAt].filter((index) => index !== -1).sort((a, b) => a - b)[0];
  if (dynamicAt !== undefined) {
    const staticPrefix = specifier.slice(0, dynamicAt);
    const slashAt = staticPrefix.lastIndexOf("/");
    const directorySpecifiers = [staticPrefix];
    if (slashAt !== -1) directorySpecifiers.push(staticPrefix.slice(0, slashAt + 1));
    for (const directorySpecifier of directorySpecifiers) {
      const directory = resolveAssetCandidate(directorySpecifier, importer, frontendRoot, assetsRoot);
      if (directory && markCandidate(directory, assetIndex, referenced)) return;
    }
    return;
  }

  const candidate = resolveAssetCandidate(specifier, importer, frontendRoot, assetsRoot);
  if (candidate) markCandidate(candidate, assetIndex, referenced);
}

function isSourceFile(filePath, assetsRoot) {
  if (isInside(assetsRoot, filePath)) return false;
  return SOURCE_EXTENSIONS.has(path.extname(filePath).toLowerCase());
}

export function findDeadAssets({ frontendRoot }) {
  const srcRoot = path.join(frontendRoot, "src");
  const assetsRoot = path.join(srcRoot, "assets");
  const assetPaths = walkFiles(assetsRoot).map((filePath) => path.normalize(filePath));
  const assetIndex = new Map(
    assetPaths.map((filePath) => [filePath, toPosix(path.relative(assetsRoot, filePath))]),
  );
  const sourceFiles = [
    path.join(frontendRoot, "index.html"),
    ...walkFiles(srcRoot),
  ].filter((filePath) => existsSync(filePath) && isSourceFile(filePath, assetsRoot));

  const referenced = new Set();
  for (const sourceFile of sourceFiles) {
    const source = readFileSync(sourceFile, "utf8");
    for (const literal of extractStringLiterals(source)) {
      markSpecifier(literal, sourceFile, frontendRoot, assetsRoot, assetIndex, referenced);
    }
  }

  const deadAssets = assetPaths
    .filter((filePath) => !referenced.has(filePath))
    .map((filePath) => assetIndex.get(filePath))
    .sort();
  return {
    assetCount: assetPaths.length,
    deadAssets,
    sourceCount: sourceFiles.length,
  };
}

function writeFixture(root, relativePath, content = "fixture") {
  const filePath = path.join(root, relativePath);
  mkdirSync(path.dirname(filePath), { recursive: true });
  writeFileSync(filePath, content);
}

function runSelfTest() {
  const root = mkdtempSync(path.join(tmpdir(), "parlor-dead-assets-"));
  try {
    for (const asset of [
      "dead.webp",
      "static.webp",
      "url.webp",
      "css.webp",
      "entry.webp",
      "test-only.webp",
      "dynamic/one.webp",
      "dynamic/two.webp",
      "nested/one.webp",
      "glob/one.webp",
    ]) {
      writeFixture(root, path.join("src", "assets", asset));
    }
    writeFixture(root, "index.html", '<script type="module" src="/src/assets/entry.webp"></script>');
    writeFixture(root, path.join("src", "pages", "references.ts"), `
      import staticUrl from "../assets/static.webp";
      const urlAsset = new URL("../assets/url.webp", import.meta.url);
      const load = (name) => import(\`../assets/dynamic/\${name}\`);
      const loadNested = (subpath) => import(\`../assets/nested\${subpath}\`);
      const globbed = import.meta.glob("../assets/glob/**/*.webp");
      void staticUrl; void urlAsset; void load; void loadNested; void globbed;
    `);
    writeFixture(root, path.join("src", "styles", "site.css"), ".x { background: url(../assets/css.webp); }");
    writeFixture(root, path.join("src", "pages", "test-only.test.ts"), 'import "../assets/test-only.webp";');

    const result = findDeadAssets({ frontendRoot: root });
    assert.deepStrictEqual(result.deadAssets, ["dead.webp"]);
    assert.equal(result.assetCount, 10);
    console.log("OK: check-dead-assets self-test passed static, URL, CSS, dynamic import, glob, and test fixture cases.");
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
}

function main() {
  if (process.argv.includes("--self-test")) {
    runSelfTest();
    return;
  }
  const frontendRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
  const result = findDeadAssets({ frontendRoot });
  if (result.deadAssets.length > 0) {
    console.error("Dead static assets under frontend/src/assets:");
    for (const asset of result.deadAssets) console.error(`- ${asset}`);
    process.exit(1);
  }
  if (result.assetCount === 0) {
    console.log(`OK: frontend/src/assets contains no files; scanned ${result.sourceCount} source files.`);
  } else {
    console.log(
      `OK: ${result.assetCount} assets are referenced; scanned ${result.sourceCount} source files.`,
    );
  }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main();
}
