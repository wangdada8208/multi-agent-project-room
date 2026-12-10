import { defineConfig, type Plugin, type ViteDevServer } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

const reactRouterProduction = (file: string) => decodeURIComponent(new URL(`./node_modules/react-router/dist/production/${file}`, import.meta.url).pathname);

const downloadsWithoutSpaFallback: Plugin = {
  name: "downloads-without-spa-fallback",
  configureServer: ({ middlewares }) => serveDownloadsAsFiles(middlewares),
  configurePreviewServer: ({ middlewares }) => serveDownloadsAsFiles(middlewares),
};


const reactNamespaceInterop: Plugin = {
  name: "react-namespace-interop",
  apply: "build",
  transform(source, id) {
    if (!/\/node_modules\/(?:cmdk|vaul|@radix-ui)\//.test(id)) return;
    let count = 0;
    const transformed = source.replace(/import\s*\*\s*as\s*([A-Za-z_$][\w$]*)\s*from\s*["']react["']\s*;?/g, (_match, namespace: string) => {
      const local = `__reactNamespace${count++}`;
      return `import ${local} from "react";const ${namespace}=${local};`;
    });
    return transformed === source ? undefined : transformed;
  },
};

const externalGlisseStyles: Plugin = {
  name: "external-glisse-styles",
  apply: "build",
  transform(source, id) {
    if (!/\/node_modules\/glisse\/dist\/index\.js$/.test(id)) return;
    // main.tsx imports glisse/styles.css before the app's CSS.
    const injectStyles = "insertStyles(styles_default);";
    if (source.indexOf(injectStyles) === -1) {
      this.error("Glisse changed its stylesheet loader. Check it against the production CSP.");
    }
    return source.replace(injectStyles, "");
  },
};

// sonner / vaul inject a <style> tag at runtime; production CSP (style-src 'self') blocks it and logs console errors.
// Their CSS ships as static files instead (sonner/dist/styles.css, components/ui/vaul-structure.css).
const INJECTED_STYLE_LIBRARIES = [
  { name: "sonner", file: /\/node_modules\/sonner\/dist\/index\.mjs$/ },
  { name: "vaul", file: /\/node_modules\/vaul\/dist\/index\.mjs$/ },
];
const INJECTED_STYLE_CALL = /^__insertCSS\("(?:[^"\\]|\\.)*"\);?$/m;

const externalInjectedStyles: Plugin = {
  name: "external-injected-styles",
  apply: "build",
  transform(source, id) {
    const library = INJECTED_STYLE_LIBRARIES.filter((entry) => entry.file.test(id))[0];
    if (!library) return;
    if (!INJECTED_STYLE_CALL.test(source)) {
      this.error(`${library.name} changed its stylesheet injector. Check it against the production CSP.`);
    }
    return source.replace(INJECTED_STYLE_CALL, "");
  },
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

export default defineConfig(({ command }) => ({
  resolve: command === "build" ? {
    alias: [
      { find: "react-router/dom", replacement: reactRouterProduction("dom-export.mjs") },
      { find: "react-router", replacement: reactRouterProduction("index.mjs") },
    ],
  } : {},
  plugins: [downloadsWithoutSpaFallback, reactNamespaceInterop, externalGlisseStyles, externalInjectedStyles, react(), tailwindcss()],
  optimizeDeps: {
    exclude: ["@xmtp/wasm-bindings", "@xmtp/browser-sdk"],
  },
  build: {
    // font-src 'self' rejects data: fonts; never inline font files.
    assetsInlineLimit: (filePath: string) => (/\.(woff2?|ttf|otf)$/.test(filePath) ? false : undefined),
    rollupOptions: {
      output: {
        manualChunks(id) {
          const has = (sub: string) => id.indexOf(sub) !== -1;
          if (has("\u0000vite/preload-helper.js")) return "vite-runtime";
          if (
            has("/components/ui/GlassCard.tsx") ||
            has("/components/ui/StatusDot.tsx") ||
            has("/components/ui/EmptyState.tsx") ||
            has("/components/ui/DockCard.tsx") ||
            has("/components/ui/LogRow.tsx") ||
            has("/components/ui/Kbd.tsx") ||
            has("/components/ui/TextShimmer.tsx")
          ) {
            return "glisseCompat";
          }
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
            return "vendor-zustand";
          }
          if (
            has("/viem/") ||
            has("@noble/") ||
            has("@scure/") ||
            has("/ox/")
          ) {
            return "vendor-crypto";
          }
          if (
            has("/lucide-react/dist/esm/icons/copy.mjs") ||
            has("/lucide-react/dist/esm/icons/house.mjs") ||
            has("/lucide-react/dist/esm/icons/refresh-cw.mjs") ||
            has("/lucide-react/dist/esm/icons/triangle-exclamation-point.mjs") ||
            has("/lucide-react/dist/esm/icons/x.mjs") ||
            (has("/lucide-react/") && !has("/lucide-react/dist/esm/icons/"))
          ) {
            return "vendor-icons-entry";
          }
          if (has("lucide-react")) return "vendor-icons-routes";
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
}));
