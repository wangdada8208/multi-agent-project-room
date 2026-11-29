import { describe, expect, it } from "vitest";
import dockerfile from "./Dockerfile?raw";
import nginxConf from "./nginx.conf?raw";

describe("production static asset compression contract", () => {
  it("precompresses hashed WASM, JavaScript and CSS assets during the image build", () => {
    expect(dockerfile).toContain("npm run build");
    expect(dockerfile).toContain("dist/assets");
    expect(dockerfile).toContain("gzip -9 -k");
    expect(dockerfile).toContain("dist/assets/*.wasm dist/assets/*.js dist/assets/*.css");
  });

  it("enables gzip and gzip_static for the compressed production asset types", () => {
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
    expect(nginxConf).toContain('Cache-Control "public, max-age=31536000, immutable"');
    expect(nginxConf).toMatch(/location\s+\^~\s+\/downloads\/\s*\{\s*return\s+404;/);
  });
});
