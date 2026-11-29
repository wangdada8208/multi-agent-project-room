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
  browserIt("keeps the real 390px landing page free of horizontal overflow", async () => {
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
        expression: `(() => ({
          scrollWidth: document.documentElement.scrollWidth,
          clientWidth: document.documentElement.clientWidth,
          hasLanding: Boolean(document.querySelector('.lp')),
        }))()`,
        returnByValue: true,
      }, sessionId);
      expect(measured.result.value).toEqual({ scrollWidth: 390, clientWidth: 390, hasLanding: true });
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
