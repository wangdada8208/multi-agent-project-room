#!/usr/bin/env node
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { brotliCompressSync, constants, gzipSync } from "node:zlib";

const ENTRY_GZIP_BUDGET_BYTES = 6_000;
const FIRST_SCREEN_GZIP_BUDGET_BYTES = 100_000;
const FIRST_SCREEN_GZIP_RATCHET_BYTES = 97_363;

if (FIRST_SCREEN_GZIP_RATCHET_BYTES > FIRST_SCREEN_GZIP_BUDGET_BYTES) {
  throw new Error("the Wave 116C first-screen ratchet must stay stricter than the legacy hard cap");
}
const LANDING_ENTRY_MARKERS = ["5 个窗口来回切", "lp-template-row", "lp-scenario-preview"];

function toPosix(filePath) {
  return filePath.split(path.sep).join("/");
}

function compressedSizes(filePath) {
  const input = readFileSync(filePath);
  return {
    rawBytes: input.length,
    gzipBytes: gzipSync(input, { level: 9 }).length,
    brotliBytes: brotliCompressSync(input, {
      params: { [constants.BROTLI_PARAM_QUALITY]: 11 },
    }).length,
  };
}

function printTable(rows) {
  console.log("| file | raw bytes | gzip bytes | brotli bytes |");
  console.log("| --- | ---: | ---: | ---: |");
  for (const row of rows) {
    console.log(`| ${row.relativePath} | ${row.rawBytes} | ${row.gzipBytes} | ${row.brotliBytes} |`);
  }
}

function main() {
  const frontendRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
  const distRoot = process.argv[2]
    ? path.resolve(process.argv[2])
    : path.join(frontendRoot, "dist");
  const htmlPath = path.join(distRoot, "index.html");
  const failures = [];
  if (!existsSync(htmlPath)) {
    console.error(`First-screen chunk check failed: missing ${htmlPath}`);
    process.exit(1);
  }

  const html = readFileSync(htmlPath, "utf8");
  const directAssets = [];
  for (const match of html.matchAll(/(?:src|href)="\/(assets\/[^"]+\.(?:js|css|wasm))"/g)) {
    if (!directAssets.includes(match[1])) directAssets.push(match[1]);
  }
  if (directAssets.length === 0) failures.push("index.html has no direct JS/CSS assets");

  const assetsDirectory = path.join(distRoot, "assets");
  const assetFiles = existsSync(assetsDirectory) ? readdirSync(assetsDirectory) : [];
  const landingJsChunks = assetFiles.filter((file) => /^LandingPage-.*\.js$/.test(file));
  const landingCssChunks = assetFiles.filter((file) => /^LandingPage-.*\.css$/.test(file));
  if (landingJsChunks.length !== 1) failures.push(`expected exactly one LandingPage JS chunk, found ${landingJsChunks.length}`);
  if (landingCssChunks.length !== 1) failures.push(`expected exactly one LandingPage CSS chunk, found ${landingCssChunks.length}`);

  for (const asset of directAssets) {
    if (asset.includes("LandingPage-")) failures.push(`${asset} is directly loaded by index.html`);
    if (asset.endsWith(".wasm")) failures.push(`${asset} is a direct first-screen WASM asset`);
  }

  const scriptMatch = html.match(/<script type="module" crossorigin src="\/(assets\/index-[^"]+\.js)"/);
  if (!scriptMatch) failures.push("index.html has no module entry script");
  const entryAsset = scriptMatch?.[1];
  let entryRow = null;
  const rows = [{ relativePath: "index.html", ...compressedSizes(htmlPath) }];

  for (const asset of directAssets) {
    const filePath = path.join(distRoot, asset);
    if (!existsSync(filePath)) {
      failures.push(`${asset} is referenced by index.html but missing`);
      continue;
    }
    const row = { relativePath: toPosix(asset), ...compressedSizes(filePath) };
    rows.push(row);
    if (asset === entryAsset) entryRow = row;
  }

  if (entryRow) {
    const entrySource = readFileSync(path.join(distRoot, entryAsset), "utf8");
    for (const marker of LANDING_ENTRY_MARKERS) {
      if (entrySource.includes(marker)) failures.push(`entry ${entryAsset} still contains landing marker ${marker}`);
    }
    if (entryRow.gzipBytes > ENTRY_GZIP_BUDGET_BYTES) {
      failures.push(
        `entry ${entryAsset} gzip is ${entryRow.gzipBytes} bytes, above the ${ENTRY_GZIP_BUDGET_BYTES} byte budget`,
      );
    }
  }

  const firstScreenGzipBytes = rows.reduce((total, row) => total + row.gzipBytes, 0);
  const firstScreenBrotliBytes = rows.reduce((total, row) => total + row.brotliBytes, 0);
  const exceedsLegacyFirstScreenHardCap = firstScreenGzipBytes > FIRST_SCREEN_GZIP_BUDGET_BYTES;
  if (firstScreenGzipBytes > FIRST_SCREEN_GZIP_RATCHET_BYTES) {
    failures.push(
      `non-WASM first-screen gzip is ${firstScreenGzipBytes} bytes, above the ${FIRST_SCREEN_GZIP_RATCHET_BYTES} byte budget` +
      (exceedsLegacyFirstScreenHardCap ? ` and the legacy ${FIRST_SCREEN_GZIP_BUDGET_BYTES} byte hard cap` : ""),
    );
  }

  printTable(rows);
  console.log(`first-screen totals include index.html and every direct JS/CSS asset: gzip ${firstScreenGzipBytes}, brotli ${firstScreenBrotliBytes}.`);
  for (const file of [...landingJsChunks, ...landingCssChunks]) {
    const row = compressedSizes(path.join(assetsDirectory, file));
    console.log(`landing chunk ${file}: raw ${row.rawBytes}, gzip ${row.gzipBytes}, brotli ${row.brotliBytes}.`);
  }

  if (failures.length > 0) {
    console.error("First-screen chunk check failed:");
    for (const failure of failures) console.error(`- ${failure}`);
    process.exit(1);
  }

  console.log(
    `OK: entry gzip ${entryRow.gzipBytes} <= ${ENTRY_GZIP_BUDGET_BYTES}; ` +
    `non-WASM first-screen gzip ${firstScreenGzipBytes} <= ${FIRST_SCREEN_GZIP_RATCHET_BYTES}; ` +
    "LandingPage is a separate lazy chunk.",
  );
}

main();
