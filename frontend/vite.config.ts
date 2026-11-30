import { defineConfig, type Plugin, type ViteDevServer } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

declare const process: { getBuiltinModule(id: string): { readFileSync(path: string, encoding: "utf8"): string; writeFileSync(path: string, data: string): void } };


const routeChunkPreload: Plugin = {
  name: "route-chunk-preload",
  apply: "build",
  writeBundle(options, bundle) {
    const outDir = options.dir;
    if (!outDir) return;
    const pick = (prefix: string) => {
      for (const file of Object.keys(bundle)) {
        if (file.indexOf(`assets/${prefix}-`) === 0 && file.slice(-3) === ".js") return file;
      }
      return undefined;
    };
    const landing = pick("LandingPage");
    const home = pick("HomePage");
    const boundary = pick("WorkspaceQueryBoundary");
    if (!landing || !home || !boundary) return;
    const preload = `<script type="module">(()=>{const p=window.location.pathname;if(p==="/")import("/${landing}");else if(p==="/home"||p.indexOf("/home/")===0){import("/${home}");import("/${boundary}")}})();</script>`;
    const htmlPath = `${outDir}/index.html`;
    const fs = process.getBuiltinModule("node:fs");
    fs.writeFileSync(htmlPath, fs.readFileSync(htmlPath, "utf8").replace("<script type=\"module\" crossorigin", `${preload}<script type="module" crossorigin`));
  },
};

const downloadsWithoutSpaFallback: Plugin = {
  name: "downloads-without-spa-fallback",
  configureServer: ({ middlewares }) => serveDownloadsAsFiles(middlewares),
  configurePreviewServer: ({ middlewares }) => serveDownloadsAsFiles(middlewares),
};

function serveDownloadsAsFiles(middlewares: ViteDevServer["middlewares"]) {
  middlewares.use("/downloads", (request, response, next) => {
    // Vite's static handlers can still serve the file. Its HTML fallback skips binary requests.
    if ("headers" in request && typeof request.headers === "object") {
      request.headers = { ...request.headers, accept: "application/octet-stream" };
    }
    if ("url" in request && typeof request.url === "string" && /\.tar\.gz(?:\?|$)/.test(request.url)) {
      // Preserve the archive bytes when the static handler infers gzip as a transport encoding.
      response.setHeader("Content-Encoding", "identity");
    }
    next();
  });
}

export default defineConfig({
  plugins: [downloadsWithoutSpaFallback, routeChunkPreload, react(), tailwindcss()],
  optimizeDeps: {
    exclude: ["@xmtp/wasm-bindings", "@xmtp/browser-sdk"],
  },
  build: {
    rollupOptions: {
      output: {
        experimentalMinChunkSize: 20_000,
        manualChunks(id) {
          const has = (sub: string) => id.indexOf(sub) !== -1;
          if (has("\u0000vite/preload-helper.js")) return "vite-runtime";
          if (has("@xmtp/")) return undefined;
          if (!has("node_modules")) return undefined;
          if (
            has("/react/") ||
            has("/react-dom/") ||
            has("react-router") ||
            has("/scheduler/")
          ) {
            return "vendor-react";
          }
          if (has("@tanstack/")) {
            return "vendor-query";
          }
          if (has("/zustand/")) {
            return "vendor-state";
          }
          if (
            has("/viem/") ||
            has("@noble/") ||
            has("@scure/") ||
            has("/ox/")
          ) {
            return "vendor-crypto";
          }
          if (has("lucide-react")) {
            return "vendor-icons";
          }
          return undefined;
        },
      },
    },
  },
  server: {
    host: "0.0.0.0",
    port: 5173,
    allowedHosts: true,
    proxy: {
      "/api": "http://127.0.0.1:8000",
      "/ws": {
        target: "ws://127.0.0.1:8000",
        ws: true,
      },
      "/a2a": "http://127.0.0.1:8000",
      "/.well-known": "http://127.0.0.1:8000",
    },
  },
});
