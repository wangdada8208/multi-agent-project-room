#!/usr/bin/env node
import { existsSync, readFileSync, statSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { brotliDecompressSync, gunzipSync } from "node:zlib";
import {
  COMPRESSIBLE_EXTENSIONS,
  MIN_COMPRESSED_INPUT_BYTES,
  listCompressionTargets,
  listFiles,
} from "./precompress-static.mjs";

export const MAX_WASM_BROTLI_BYTES = 3_000_000;

function companionSourcePath(filePath) {
  for (const extension of COMPRESSIBLE_EXTENSIONS) {
    for (const suffix of [".br", ".gz"]) {
      const companionSuffix = `${extension}${suffix}`;
      if (filePath.endsWith(companionSuffix)) return filePath.slice(0, -suffix.length);
    }
  }
  return null;
}

function sameBytes(left, right) {
  return left.length === right.length && left.compare(right) === 0;
}

function decodeCompanion(kind, bytes, relativePath, failures) {
  try {
    return kind === "brotli" ? brotliDecompressSync(bytes) : gunzipSync(bytes);
  } catch (error) {
    failures.push(`${relativePath}.${kind === "brotli" ? "br" : "gz"} cannot be decompressed: ${error.message}`);
    return null;
  }
}

function checkDist(distRoot) {
  const failures = [];
  const targets = listCompressionTargets(distRoot);
  if (targets.length === 0) failures.push(`No compressible build output found in ${distRoot}`);

  for (const filePath of listFiles(distRoot)) {
    const sourcePath = companionSourcePath(filePath);
    if (!sourcePath) continue;
    const relativeCompanion = path.relative(distRoot, filePath).split(path.sep).join("/");
    if (!existsSync(sourcePath)) {
      failures.push(`${relativeCompanion} is stale because its source file is missing`);
      continue;
    }
    if (statSync(sourcePath).size < MIN_COMPRESSED_INPUT_BYTES) {
      failures.push(`${relativeCompanion} exists although its source is below ${MIN_COMPRESSED_INPUT_BYTES} bytes`);
    }
  }

  const rows = [];
  for (const target of targets) {
    const source = readFileSync(target.filePath);
    const row = { ...target };
    for (const [kind, suffix] of [
      ["gzip", ".gz"],
      ["brotli", ".br"],
    ]) {
      const companionPath = `${target.filePath}${suffix}`;
      const relativeCompanion = `${target.relativePath}${suffix}`;
      if (!existsSync(companionPath)) {
        failures.push(`${relativeCompanion} is missing`);
        continue;
      }
      const compressed = readFileSync(companionPath);
      const decoded = decodeCompanion(kind, compressed, target.relativePath, failures);
      if (decoded && !sameBytes(decoded, source)) {
        failures.push(`${relativeCompanion} does not decode back to ${target.relativePath}`);
      }
      if (kind === "gzip") row.gzipBytes = compressed.length;
      else row.brotliBytes = compressed.length;
    }
    rows.push(row);
  }

  const wasmRows = rows.filter((row) => path.basename(row.relativePath).startsWith("bindings_wasm_bg"));
  if (wasmRows.length === 0) failures.push("No bindings_wasm_bg*.wasm build output found");
  for (const row of wasmRows) {
    if (row.brotliBytes > MAX_WASM_BROTLI_BYTES) {
      failures.push(
        `${row.relativePath}.br is ${row.brotliBytes} bytes, above the ${MAX_WASM_BROTLI_BYTES} byte limit`,
      );
    }
  }

  return { failures, rows, wasmRows };
}

function sum(rows, key) {
  return rows.reduce((total, row) => total + (row[key] ?? 0), 0);
}

function printTable(rows) {
  console.log("| file | raw bytes | gzip bytes | brotli bytes |");
  console.log("| --- | ---: | ---: | ---: |");
  for (const row of rows) {
    console.log(`| ${row.relativePath} | ${row.rawBytes} | ${row.gzipBytes} | ${row.brotliBytes} |`);
  }
  console.log(`| total | ${sum(rows, "rawBytes")} | ${sum(rows, "gzipBytes")} | ${sum(rows, "brotliBytes")} |`);
}

function main() {
  const frontendRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
  const distRoot = process.argv[2]
    ? path.resolve(process.argv[2])
    : path.join(frontendRoot, "dist");
  const { failures, rows, wasmRows } = checkDist(distRoot);
  if (failures.length > 0) {
    console.error("Static compression check failed:");
    for (const failure of failures) console.error(`- ${failure}`);
    process.exit(1);
  }

  printTable(rows);
  for (const row of wasmRows) {
    console.log(
      `OK: ${row.relativePath}.br is ${row.brotliBytes} bytes ` +
      `(limit ${MAX_WASM_BROTLI_BYTES}, gzip ${row.gzipBytes}, raw ${row.rawBytes}).`,
    );
  }
  console.log(`OK: ${rows.length} precompressed files decode byte-for-byte to their build outputs.`);
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main();
}
