#!/usr/bin/env node
import { existsSync, readdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { brotliCompressSync, constants, gzipSync } from "node:zlib";

export const MIN_COMPRESSED_INPUT_BYTES = 1024;
export const BROTLI_QUALITY = 11;
export const GZIP_LEVEL = 9;
export const COMPRESSIBLE_EXTENSIONS = new Set([".wasm", ".js", ".css", ".svg", ".html"]);

function toPosix(filePath) {
  return filePath.split(path.sep).join("/");
}

export function listFiles(root) {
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

export function isCompressibleFile(filePath) {
  return COMPRESSIBLE_EXTENSIONS.has(path.extname(filePath).toLowerCase());
}

export function listCompressionTargets(distRoot) {
  if (!existsSync(distRoot)) throw new Error(`Frontend build output is missing: ${distRoot}`);
  return listFiles(distRoot)
    .filter(isCompressibleFile)
    .map((filePath) => ({
      filePath,
      relativePath: toPosix(path.relative(distRoot, filePath)),
      rawBytes: statSync(filePath).size,
    }))
    .filter((target) => target.rawBytes >= MIN_COMPRESSED_INPUT_BYTES);
}

export function compressTarget(target) {
  const input = readFileSync(target.filePath);
  const gzip = gzipSync(input, { level: GZIP_LEVEL });
  const brotli = brotliCompressSync(input, {
    params: {
      [constants.BROTLI_PARAM_QUALITY]: BROTLI_QUALITY,
    },
  });
  writeFileSync(`${target.filePath}.gz`, gzip);
  writeFileSync(`${target.filePath}.br`, brotli);
  return {
    ...target,
    gzipBytes: gzip.length,
    brotliBytes: brotli.length,
  };
}

export function precompressDist(distRoot) {
  return listCompressionTargets(distRoot).map(compressTarget);
}

function sum(rows, key) {
  return rows.reduce((total, row) => total + row[key], 0);
}

function main() {
  const frontendRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
  const distRoot = process.argv[2]
    ? path.resolve(process.argv[2])
    : path.join(frontendRoot, "dist");
  const rows = precompressDist(distRoot);
  if (rows.length === 0) throw new Error(`No compressible build output found in ${distRoot}`);

  const wasmRows = rows.filter((row) => path.basename(row.relativePath).startsWith("bindings_wasm_bg"));
  console.log(
    `Precompressed ${rows.length} files: raw ${sum(rows, "rawBytes")} bytes, ` +
    `gzip ${sum(rows, "gzipBytes")} bytes, brotli ${sum(rows, "brotliBytes")} bytes.`,
  );
  for (const row of wasmRows) {
    console.log(
      `WASM ${row.relativePath}: raw ${row.rawBytes} bytes, gzip ${row.gzipBytes} bytes, ` +
      `brotli ${row.brotliBytes} bytes.`,
    );
  }
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  main();
}
