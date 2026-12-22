import assert from "node:assert/strict";
import test from "node:test";
import { isAllowedOpenAiBaseUrl, openAiCompatibleEngine } from "./httpEngines.ts";
import { truncateUtf8Bytes } from "./types.ts";

test("isAllowedOpenAiBaseUrl allows https and loopback http while rejecting remote http", () => {
  for (const ok of [
    "https://api.x.ai/v1",
    "https://api.openai.com/v1/",
    "http://127.0.0.1:11434/v1",
    "http://127.0.0.1:8080/v1",
    "http://localhost:11434/v1",
    "http://LOCALHOST:8000",
    "http://[::1]:11434/v1",
    "http://127.0.0.1",
  ]) {
    assert.equal(isAllowedOpenAiBaseUrl(ok), true, `expected allowed: ${ok}`);
  }

  for (const bad of [
    "",
    "   ",
    "https://",
    "http://api.x.ai/v1",
    "http://192.168.1.10:11434/v1",
    "http://10.0.0.5:8080/v1",
    "http://127.0.0.1.evil.com/v1",
    "http://localhost.evil.com/v1",
    "http://127.0.0.1:80@evil.com/v1",
    "ftp://127.0.0.1:11434/v1",
  ]) {
    assert.equal(isAllowedOpenAiBaseUrl(bad), false, `expected rejected: ${bad}`);
  }
});

test("openAiCompatibleEngine accepts loopback http for local Ollama/Muse gateways", async () => {
  for (const baseUrl of [
    "http://127.0.0.1:11434/v1",
    "http://localhost:8080/v1/",
    "http://[::1]:11434/v1",
  ]) {
    let seenUrl = "";
    const engine = openAiCompatibleEngine(
      {
        kind: "openai-compatible",
        baseUrl,
        apiKey: "ollama",
        model: "qwen2.5:14b",
        timeoutMs: 5_000,
      },
      (async (input: any) => {
        seenUrl = String(input);
        return new Response(
          JSON.stringify({ choices: [{ message: { content: "local-ok" } }] }),
          { status: 200 }
        );
      }) as typeof fetch
    );
    const reply = await engine.reply({ prompt: "ping", signal: AbortSignal.timeout(5_000) });
    assert.equal(reply, "local-ok");
    assert.ok(seenUrl.endsWith("/v1/chat/completions"));
  }
});

test("openAiCompatibleEngine rejects non-loopback http baseUrl", async () => {
  const engine = openAiCompatibleEngine({
    kind: "openai-compatible",
    baseUrl: "http://example.com/v1",
    apiKey: "secret",
    model: "m",
    timeoutMs: 5_000,
  });
  await assert.rejects(
    () => engine.reply({ prompt: "ping", signal: AbortSignal.timeout(5_000) }),
    /must be https/
  );
});


test("openAiCompatibleEngine rejects an unbounded oversized JSON response body", async () => {
  const hugeContent = "x".repeat(1024 * 1024 + 128);
  const engine = openAiCompatibleEngine(
    { kind: "openai-compatible", baseUrl: "https://api.example/v1", apiKey: "k", model: "m", timeoutMs: 5_000 },
    (async () => new Response(JSON.stringify({ choices: [{ message: { content: hugeContent } }] }), { status: 200 })) as typeof fetch
  );
  await assert.rejects(engine.reply({ prompt: "ping", signal: AbortSignal.timeout(5_000) }));
});

test("openAiCompatibleEngine truncates reply text at the engine output byte cap", async () => {
  const oversized = "x".repeat(70 * 1024);
  const engine = openAiCompatibleEngine(
    { kind: "openai-compatible", baseUrl: "https://api.example/v1", apiKey: "k", model: "m", timeoutMs: 5_000 },
    (async () => new Response(JSON.stringify({ choices: [{ message: { content: oversized } }] }), { status: 200 })) as typeof fetch
  );
  const reply = await engine.reply({ prompt: "ping", signal: AbortSignal.timeout(5_000) });
  assert.ok(Buffer.byteLength(reply, "utf8") <= 64 * 1024);
  assert.ok(Buffer.byteLength(reply, "utf8") < Buffer.byteLength(oversized, "utf8"));
});

test("webhookEngine rejects an unbounded oversized JSON response body", async () => {
  const { webhookEngine } = await import("./httpEngines.ts");
  const hugeText = "x".repeat(1024 * 1024 + 128);
  const engine = webhookEngine(
    { kind: "webhook", url: "https://hook.example/ask", secret: "s", timeoutMs: 5_000 },
    (async () => new Response(JSON.stringify({ text: hugeText }), { status: 200 })) as typeof fetch
  );
  await assert.rejects(engine.reply({ prompt: "ping", signal: AbortSignal.timeout(5_000) }));
});

test("httpModelEngine truncates legacy reply text at the engine output byte cap", async () => {
  const { httpModelEngine } = await import("./httpEngines.ts");
  const oversized = "x".repeat(70 * 1024);
  const engine = httpModelEngine(
    { kind: "http-model", url: "https://model.example/complete", apiKey: "k", timeoutMs: 5_000 },
    (async () => new Response(JSON.stringify({ text: oversized }), { status: 200 })) as typeof fetch
  );
  const reply = await engine.reply({ prompt: "ping", signal: AbortSignal.timeout(5_000) });
  assert.ok(Buffer.byteLength(reply, "utf8") <= 64 * 1024);
  assert.ok(Buffer.byteLength(reply, "utf8") < Buffer.byteLength(oversized, "utf8"));
});

test("truncateUtf8Bytes backs off to a valid UTF-8 boundary at the 64 KiB cap", () => {
  const maxBytes = 64 * 1024;
  for (const prefixLength of [65532, 65533, 65534, 65535]) {
    const input = `${"a".repeat(prefixLength)}😀xxxxx`;
    const truncated = truncateUtf8Bytes(input, maxBytes);
    assert.ok(Buffer.byteLength(truncated, "utf8") <= maxBytes, `prefix ${prefixLength} exceeds cap`);
    assert.ok(!truncated.includes("�"), `prefix ${prefixLength} introduced a replacement character`);
    if (prefixLength === 65532) {
      assert.equal(Buffer.byteLength(truncated, "utf8"), maxBytes);
      assert.ok(truncated.endsWith("😀"));
    } else {
      assert.equal(Buffer.byteLength(truncated, "utf8"), prefixLength);
      assert.ok(!truncated.includes("😀"));
    }
  }
});

test("truncateUtf8Bytes does not split a three-byte UTF-8 character", () => {
  const maxBytes = 64 * 1024;
  const input = `${"a".repeat(maxBytes - 2)}中tail`;
  const truncated = truncateUtf8Bytes(input, maxBytes);
  assert.equal(Buffer.byteLength(truncated, "utf8"), maxBytes - 2);
  assert.ok(!truncated.includes("中"));
  assert.ok(!truncated.includes("�"));
});


test("HTTP engines disable redirect following so a configured endpoint cannot forward room prompts elsewhere", async () => {
  const { httpModelEngine, webhookEngine } = await import("./httpEngines.ts");
  const engines = [
    openAiCompatibleEngine(
      { kind: "openai-compatible", baseUrl: "https://api.example/v1", apiKey: "k", model: "m", timeoutMs: 5_000 },
      (async (_input: unknown, init?: RequestInit) => {
        assert.equal(init?.redirect, "error");
        return new Response(JSON.stringify({ choices: [{ message: { content: "ok" } }] }), { status: 200 });
      }) as typeof fetch
    ),
    webhookEngine(
      { kind: "webhook", url: "https://hook.example/ask", secret: "s", timeoutMs: 5_000 },
      (async (_input: unknown, init?: RequestInit) => {
        assert.equal(init?.redirect, "error");
        return new Response(JSON.stringify({ text: "ok" }), { status: 200 });
      }) as typeof fetch
    ),
    httpModelEngine(
      { kind: "http-model", url: "https://model.example/complete", apiKey: "k", timeoutMs: 5_000 },
      (async (_input: unknown, init?: RequestInit) => {
        assert.equal(init?.redirect, "error");
        return new Response(JSON.stringify({ text: "ok" }), { status: 200 });
      }) as typeof fetch
    ),
  ];

  for (const engine of engines) {
    assert.equal(await engine.reply({ prompt: "ping", signal: AbortSignal.timeout(5_000) }), "ok");
  }
});


test("webhookEngine and httpModelEngine reject remote plaintext-http URLs before any network call", async () => {
  const { httpModelEngine, webhookEngine } = await import("./httpEngines.ts");
  let calls = 0;
  const countingFetch = (async () => {
    calls += 1;
    return new Response(JSON.stringify({ text: "must-not-send" }), { status: 200 });
  }) as typeof fetch;
  const webhook = webhookEngine(
    { kind: "webhook", url: "http://hook.example/ask", secret: "s", timeoutMs: 5_000 },
    countingFetch
  );
  const legacy = httpModelEngine(
    { kind: "http-model", url: "http://model.example/complete", apiKey: "k", timeoutMs: 5_000 },
    countingFetch
  );
  await assert.rejects(webhook.reply({ prompt: "room plaintext", signal: AbortSignal.timeout(100) }), /must be https or loopback http/);
  await assert.rejects(legacy.reply({ prompt: "room plaintext", signal: AbortSignal.timeout(100) }), /must be https or loopback http/);
  assert.equal(calls, 0);
});

test("webhookEngine accepts loopback http for local bridge endpoints", async () => {
  const { webhookEngine } = await import("./httpEngines.ts");
  const engine = webhookEngine(
    { kind: "webhook", url: "http://127.0.0.1:9000/webhook", secret: "s", timeoutMs: 5_000 },
    (async () => new Response(JSON.stringify({ text: "local-ok" }), { status: 200 })) as typeof fetch
  );
  assert.equal(await engine.reply({ prompt: "ping", signal: AbortSignal.timeout(100) }), "local-ok");
});
