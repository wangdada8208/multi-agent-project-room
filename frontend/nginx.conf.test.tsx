import { createHash } from "node:crypto";
import { describe, expect, it } from "vitest";
import dockerfile from "./Dockerfile?raw";
import nginxConf from "./nginx.conf?raw";
import unlockSource from "./src/components/XmtpUnlock.tsx?raw";
import keyboardHelpSource from "./src/components/ShortcutHelpModal.tsx?raw";

describe("production static asset compression contract", () => {
  it("builds and verifies Brotli and gzip companions before composing the runtime image", () => {
    expect(dockerfile).toContain("npm run build");
    expect(dockerfile).toContain("apk add --no-cache nginx nginx-mod-http-brotli");
    expect(dockerfile).toContain("nginx -t");
    expect(dockerfile).toContain("/etc/nginx/http.d/default.conf");
    expect(dockerfile).not.toContain("gzip -9 -k");
  });

  it("enables Brotli static, gzip, and gzip_static for the compressed production asset types", () => {
    expect(nginxConf).toContain("brotli_static on;");
    expect(nginxConf).toContain("gzip on;");
    expect(nginxConf).toContain("gzip_static on;");
    expect(nginxConf).toContain("gzip_vary on;");
    expect(nginxConf).toContain("gzip_comp_level 6;");
    const gzipTypes = nginxConf.match(/gzip_types\s+([^;]+);/)?.[1] ?? "";
    for (const type of ["application/wasm", "application/javascript", "text/css", "application/json", "image/svg+xml"]) {
      expect(gzipTypes).toContain(type);
    }
  });

  it("caches hashed assets immutably while keeping downloads closed", () => {
    expect(nginxConf).toMatch(/location\s+\^~\s+\/assets\/\s*\{/);
    expect(nginxConf).toContain('~^/assets/ "public, max-age=31536000, immutable";');
    expect(nginxConf).toContain("add_header Cache-Control $frontend_cache_control always;");
    expect(nginxConf).toMatch(/location\s+\^~\s+\/downloads\/\s*\{\s*return\s+404;/);
  });

  it("keeps browser protection headers inherited by all locations", () => {
    const [serverHeaders, ...locations] = nginxConf.split(/^    location /m);
    expect(serverHeaders).toContain('X-Content-Type-Options "nosniff" always;');
    expect(serverHeaders).toContain('Referrer-Policy "no-referrer" always;');
    expect(serverHeaders).toContain('X-Frame-Options "DENY" always;');
    expect(serverHeaders).toContain('Permissions-Policy "camera=(), microphone=(), geolocation=()" always;');
    expect(serverHeaders).toMatch(/add_header Content-Security-Policy "default-src 'none';[^"]+" always;/);
    expect(locations.join("")).not.toContain("add_header");
  });

  it.each([200, 401])("sends exactly one copy of every security header on %i responses", () => {
    const [serverHeaders] = nginxConf.split(/^    location /m);
    const expected: [string, string][] = [
      ["X-Content-Type-Options", "nosniff"],
      ["Referrer-Policy", "no-referrer"],
      ["X-Frame-Options", "DENY"],
    ];
    for (const [header, value] of expected) {
      const edgeDirective = `add_header ${header} "${value}" always;`;
      expect(serverHeaders.split(edgeDirective)).toHaveLength(2);
      for (const path of ["/api/", "/a2a"]) {
        const block = nginxConf.split(`location ${path} {`)[1]?.split("}")[0] ?? "";
        expect(block.split(`proxy_hide_header ${header};`)).toHaveLength(2);
      }
    }
  });

  it("hides backend copies at every backend proxy boundary so nginx owns the single edge copy", () => {
    const blocks = [...nginxConf.matchAll(/location\s+[^{]+\{([\s\S]*?)\n    \}/g)]
      .map((match) => match[1])
      .filter((block) => block.includes("proxy_pass http://backend:8000;"));
    expect(blocks.length).toBeGreaterThanOrEqual(6);
    for (const block of blocks) {
      for (const header of ["X-Content-Type-Options", "Referrer-Policy", "X-Frame-Options"]) {
        expect(block.split(`proxy_hide_header ${header};`)).toHaveLength(2);
      }
    }
  });

  it("authorizes only the known static inline styles used by the authenticated UI", () => {
    const styleSources = nginxConf.match(/\bstyle-src ([^;]+);/)?.[1] ?? "";
    expect(unlockSource).not.toContain("UNLOCK_TOUCH_CSS");
    expect(unlockSource).not.toContain("<style");
    const staticStyles = [
      keyboardHelpSource.match(/const SHORTCUT_HELP_LAYOUT_CSS = `([^`]+)`;/)?.[1],
    ];
    const expectedHashes = staticStyles.map((style) => {
      if (!style) throw new Error("Update the CSP when an authenticated CSS template changes.");
      return `'sha256-${createHash("sha256").update(style).digest("base64")}'`;
    });
    expect(styleSources.match(/'sha256-[^']+'/g)).toEqual(expectedHashes);
    expect(styleSources).not.toContain("'unsafe-inline'");
  });
});
