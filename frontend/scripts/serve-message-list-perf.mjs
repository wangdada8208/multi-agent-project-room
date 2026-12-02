import { createServer } from "node:http";
import { readFile } from "node:fs/promises";
import { extname, join } from "node:path";
import { readdirSync } from "node:fs";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("../dist-message-list-perf/", import.meta.url));
const types = new Map([[".js", "text/javascript"], [".css", "text/css"], [".html", "text/html"], [".map", "application/json"]]);
const server = createServer(async (request, response) => {
  try {
    const requestPath = request.url?.split("?")[0] ?? "/";
    if (requestPath === "/" || requestPath === "/index.html") {
      response.setHeader("content-type", "text/html; charset=utf-8");
      const css = readdirSync(join(root, "assets")).find((name) => name.endsWith(".css"));
      response.end(`<!doctype html><html><head><meta charset="utf-8"><link rel="stylesheet" href="/assets/${css}"></head><body><script type="module" src="/fixture.js"></script></body></html>`);
      return;
    }
    const path = join(root, decodeURIComponent(requestPath));
    const body = await readFile(path);
    response.setHeader("content-type", types.get(extname(path)) ?? "application/octet-stream");
    response.end(body);
  } catch {
    response.statusCode = 404;
    response.end("not found");
  }
});
server.listen(4199, "127.0.0.1", () => console.log("message-list perf fixture on http://127.0.0.1:4199/"));
