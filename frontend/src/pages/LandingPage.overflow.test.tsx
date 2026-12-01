// @vitest-environment node
// @ts-nocheck
import { spawn, spawnSync } from "node:child_process";
import { mkdtemp, rm } from "node:fs/promises";
import { createServer as createNetServer } from "node:net";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { describe, expect, it } from "vitest";

const chromiumPath = (spawnSync("sh", ["-lc", "command -v chromium || command -v chromium-browser || command -v google-chrome || command -v google-chrome-stable"], { encoding: "utf8" }).stdout || "")
  .trim()
  .split("\n")[0];
const browserIt = chromiumPath && !process.env.CI ? it : it.skip;

const delay = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function reservePort() {
  const server = createNetServer();
  await new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", resolve);
  });
  const address = server.address();
  if (!address || typeof address === "string") throw new Error("Could not reserve a TCP port");
  await new Promise((resolve) => server.close(resolve));
  return address.port;
}

function connectCdp(wsUrl) {
  const ws = new WebSocket(wsUrl);
  const pending = new Map();
  let nextId = 0;

  ws.addEventListener("message", (event) => {
    if (typeof event.data !== "string") return;
    const message = JSON.parse(event.data);
    if (!message.id || !pending.has(message.id)) return;
    const request = pending.get(message.id);
    pending.delete(message.id);
    if (message.error) request.reject(new Error(message.error.message || "CDP request failed"));
    else request.resolve(message.result);
  });

  return new Promise((resolve, reject) => {
    ws.addEventListener("error", () => reject(new Error("Could not connect to Chromium")), { once: true });
    ws.addEventListener("open", () => resolve({
      send(method, params = {}, sessionId) {
        nextId += 1;
        const id = nextId;
        ws.send(JSON.stringify(sessionId ? { id, method, params, sessionId } : { id, method, params }));
        return new Promise((resolveRequest, rejectRequest) => pending.set(id, { resolve: resolveRequest, reject: rejectRequest }));
      },
      close: () => ws.close(),
    }), { once: true });
  });
}

async function startChromium(userDir, debugPort) {
  const child = spawn(chromiumPath, [
    "--headless=new",
    "--no-sandbox",
    "--disable-gpu",
    "--disable-dev-shm-usage",
    `--user-data-dir=${userDir}`,
    `--remote-debugging-port=${debugPort}`,
    "about:blank",
  ], { stdio: ["ignore", "ignore", "pipe"] });

  let output = "";
  child.stderr.on("data", (chunk) => {
    output += chunk.toString();
  });
  for (let attempt = 0; attempt < 100; attempt += 1) {
    if (child.exitCode !== null) throw new Error(`Chromium exited before DevTools started: ${output.slice(-500)}`);
    try {
      const response = await fetch(`http://127.0.0.1:${debugPort}/json/version`);
      if (response.ok) {
        const version = await response.json();
        return { child, wsUrl: version.webSocketDebuggerUrl };
      }
    } catch {
    }
    await delay(100);
  }
  throw new Error(`Chromium DevTools did not start: ${output.slice(-500)}`);
}

describe("LandingPage mobile overflow", () => {
  browserIt("keeps the real 390px dark landing page readable and free of horizontal overflow", async () => {
    const port = await reservePort();
    const debugPort = await reservePort();
    const userDir = await mkdtemp(join(tmpdir(), "parlor-lp390-"));
    let viteServer;
    let chrome;
    let cdp;

    try {
      const { createServer } = await import("vite");
      viteServer = await createServer({
        root: process.cwd(),
        server: { host: "127.0.0.1", port, strictPort: true },
        logLevel: "silent",
      });
      await viteServer.listen();

      const started = await startChromium(userDir, debugPort);
      chrome = started.child;
      cdp = await connectCdp(started.wsUrl);
      const { targetId } = await cdp.send("Target.createTarget", { url: "about:blank" });
      const { sessionId } = await cdp.send("Target.attachToTarget", { targetId, flatten: true });
      await cdp.send("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true }, sessionId);
      await cdp.send("Emulation.setEmulatedMedia", {
        features: [{ name: "prefers-color-scheme", value: "dark" }],
      }, sessionId);
      await cdp.send("Page.enable", {}, sessionId);
      await cdp.send("Page.navigate", { url: `http://127.0.0.1:${port}/` }, sessionId);

      let ready = false;
      for (let attempt = 0; attempt < 80; attempt += 1) {
        const response = await cdp.send("Runtime.evaluate", {
          expression: "document.readyState === 'complete' && Boolean(document.querySelector('.lp-hero-stage'))",
          returnByValue: true,
        }, sessionId);
        if (response.result.value) {
          ready = true;
          break;
        }
        await delay(100);
      }
      expect(ready).toBe(true);

      const measured = await cdp.send("Runtime.evaluate", {
        expression: `(() => {
          const rgba = (color) => {
            const parts = (color.match(/[0-9.]+/g) || []).map(Number);
            return [parts[0] ?? 0, parts[1] ?? 0, parts[2] ?? 0, parts.length > 3 ? parts[3] : 1];
          };
          const channel = (value) => {
            const scaled = value / 255;
            return scaled <= 0.04045 ? scaled / 12.92 : Math.pow((scaled + 0.055) / 1.055, 2.4);
          };
          const luminance = (color) => 0.2126 * channel(color[0]) + 0.7152 * channel(color[1]) + 0.0722 * channel(color[2]);
          const composite = (foreground, background) => {
            const alpha = foreground[3] ?? 1;
            if (alpha >= 1) return foreground;
            return [
              foreground[0] * alpha + background[0] * (1 - alpha),
              foreground[1] * alpha + background[1] * (1 - alpha),
              foreground[2] * alpha + background[2] * (1 - alpha),
              1,
            ];
          };
          const contrast = (foreground, background) => {
            const first = luminance(foreground);
            const second = luminance(background);
            return (Math.max(first, second) + 0.05) / (Math.min(first, second) + 0.05);
          };
          const measure = () => {
            const landing = document.querySelector('.lp');
            const pageBg = rgba(getComputedStyle(landing).backgroundColor);
            const product = document.querySelector('.lp-product-window');
            const productBg = rgba(getComputedStyle(product).backgroundColor);
            const selector = '.lp-nav__primary, .lp-nav__guide, .lp-cta .ui-button--primary, .lp-cta .ui-button--secondary, .lp-final .ui-button--primary';
            const buttons = [...document.querySelectorAll(selector)]
              .filter((element) => element.checkVisibility())
              .map((element) => {
                const style = getComputedStyle(element);
                const background = composite(rgba(style.backgroundColor), pageBg);
                const foreground = rgba(style.color);
                return {
                  text: element.textContent.replace(/\\s+/g, ' ').trim(),
                  ratio: contrast(foreground, background),
                  color: style.color,
                  background: style.backgroundColor,
                };
              });
            const touchTargets = [...document.querySelectorAll('.lp a, .lp button')]
              .filter((element) => element.checkVisibility())
              .map((element) => {
                const rect = element.getBoundingClientRect();
                return {
                  text: element.textContent.replace(/\s+/g, ' ').trim().slice(0, 48),
                  height: rect.height,
                  width: rect.width,
                };
              });
            return {
              pageLuminance: luminance(pageBg),
              productLuminance: luminance(productBg),
              buttons,
              touchTargets,
            };
          };
          const darkAttribute = measure();
          document.documentElement.removeAttribute('data-theme');
          const mediaFallback = measure();
          return {
            scrollWidth: document.documentElement.scrollWidth,
            clientWidth: document.documentElement.clientWidth,
            hasLanding: Boolean(document.querySelector('.lp')),
            darkAttribute,
            mediaFallback,
          };
        })()`,
        returnByValue: true,
      }, sessionId);
      const result = measured.result.value;
      expect(result.scrollWidth).toBe(390);
      expect(result.clientWidth).toBe(390);
      expect(result.hasLanding).toBe(true);
      for (const mode of [result.darkAttribute, result.mediaFallback]) {
        expect(mode.pageLuminance).toBeLessThan(0.25);
        expect(mode.productLuminance).toBeLessThan(0.35);
        expect(mode.buttons.length).toBeGreaterThanOrEqual(4);
        for (const button of mode.buttons) {
          expect(button.ratio, `${button.text} contrast ${button.color} on ${button.background}`).toBeGreaterThanOrEqual(4.5);
        }
      }
      expect(result.darkAttribute.touchTargets.length).toBeGreaterThanOrEqual(12);
      for (const target of result.darkAttribute.touchTargets) {
        expect(target.height, `${target.text} touch height`).toBeGreaterThanOrEqual(44);
      }
    } finally {
      if (cdp) {
        try {
          await cdp.send("Browser.close");
        } catch {
        }
        cdp.close();
      }
      if (chrome && chrome.exitCode === null) {
        chrome.kill("SIGKILL");
        await Promise.race([new Promise((resolve) => chrome.once("exit", resolve)), delay(1000)]);
      }
      await viteServer?.close();
      let removeError;
      for (let attempt = 0; attempt < 8; attempt += 1) {
        try {
          await rm(userDir, { recursive: true, force: true });
          removeError = undefined;
          break;
        } catch (error) {
          removeError = error;
          await delay(100);
        }
      }
      if (removeError) throw removeError;
    }
  }, 30_000);
});
