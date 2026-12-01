import assert from "node:assert/strict";
import test from "node:test";
import * as fc from "fast-check";
import {
  ASSISTANT_DISCOVERY_SPECS,
  sanitizeAssistantDiscoveryReport,
  type AssistantDiscoveryReport,
} from "../helper/discoverAssistants.ts";
import { binaryText, hexText, PROPERTY_RUNS, propertySeed, unicodeText } from "./propertyTestUtils.ts";

const FALLBACK_CHECKED_AT = "2026-12-02T00:00:00.000Z";
const CONTROL_RE = /[\x00-\x1f\x7f-\x9f]/;
const SEMVER_RE = /^(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$/;

const secretArb = fc.oneof(
  hexText(24).map((token) => `sk-live-${token}`),
  hexText(24).map((token) => `Bearer ${token}`),
  hexText(64).map((token) => `0x${token}`),
  hexText(20).map((token) => `api_key=${token}`),
  hexText(20).map((token) => `cookie: session=${token}`),
  fc.constant(`-----BEGIN ${"PRIVATE"} KEY-----`)
);
const hostPathArb = fc.oneof(
  unicodeText(1, 10).map((name) => `/home/${name}/private`),
  unicodeText(1, 10).map((name) => `/Users/${name}/private`),
  unicodeText(1, 10).map((name) => `C:\\Users\\${name}\\private`)
);
const noiseArb = fc.oneof(
  unicodeText(0, 160),
  binaryText(0, 160),
  fc.string({ minLength: 900, maxLength: 1400 }),
  secretArb,
  hostPathArb
);
const idArb = fc.oneof(
  fc.constantFrom(...ASSISTANT_DISCOVERY_SPECS.map((spec) => spec.id)),
  unicodeText(0, 24),
  binaryText(0, 24)
);
const scalarArb = fc.oneof(
  fc.boolean(),
  fc.integer(),
  unicodeText(0, 32),
  binaryText(0, 32),
  fc.constant(null),
  fc.constant(undefined)
);

function assertReportSchema(report: AssistantDiscoveryReport): void {
  assert.deepEqual(Object.keys(report), ["assistants", "checkedAt"]);
  assert.match(report.checkedAt, /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,3})?Z$/);
  assert.ok(report.checkedAt.length <= 32);
  assert.equal(report.assistants.length, ASSISTANT_DISCOVERY_SPECS.length);
  assert.deepEqual(report.assistants.map((item) => item.id), ASSISTANT_DISCOVERY_SPECS.map((spec) => spec.id));
  for (const [index, item] of report.assistants.entries()) {
    const spec = ASSISTANT_DISCOVERY_SPECS[index];
    assert.equal(item.displayName, spec.displayName);
    assert.equal(typeof item.installed, "boolean");
    if (item.installed) {
      assert.deepEqual(Object.keys(item).sort(), ["displayName", "id", "installed", "status", "statusLabel", ...(item.version ? ["version"] : [])].sort());
      assert.equal(item.status, "ready");
      assert.equal(item.statusLabel, "已安装，可直接接入");
      if (item.version !== undefined) {
        assert.ok(item.version.length <= 32);
        assert.match(item.version, SEMVER_RE);
      }
    } else {
      assert.deepEqual(Object.keys(item).sort(), ["displayName", "id", "installed", "status", "statusLabel"].sort());
      assert.equal(item.status, "not_installed");
      assert.equal(item.statusLabel, "未安装");
    }
  }
}

test("property: arbitrary version noise is either dropped or reduced to one bounded semantic version", () => {
  fc.assert(
    fc.property(noiseArb, secretArb, hostPathArb, (noise, secret, hostPath) => {
      const input = {
        assistants: [
          {
            id: "claude",
            displayName: hostPath,
            installed: true,
            status: secret,
            statusLabel: secret,
            version: `${noise}\n${secret}\n${hostPath}`,
          },
        ],
        checkedAt: `${secret}\n${hostPath}`,
      };
      const report = sanitizeAssistantDiscoveryReport(input, FALLBACK_CHECKED_AT);
      assertReportSchema(report);
      const wire = JSON.stringify(report);
      assert.equal(wire.includes(secret), false);
      assert.equal(wire.includes(hostPath), false);
      assert.equal(CONTROL_RE.test(wire), false);
      assert.ok(wire.length < 1200);
    }),
    { seed: propertySeed(61), numRuns: PROPERTY_RUNS }
  );
});

test("property: arbitrary assistant-shaped input always normalizes to the exact whitelist schema", () => {
  const rawAssistantArb = fc.record({
    id: idArb,
    displayName: noiseArb,
    installed: scalarArb,
    status: noiseArb,
    statusLabel: noiseArb,
    version: noiseArb,
    extra: noiseArb,
  });

  fc.assert(
    fc.property(
      fc.array(rawAssistantArb, { minLength: 0, maxLength: 10 }),
      noiseArb,
      secretArb,
      hostPathArb,
      (assistants, checkedAt, secret, hostPath) => {
        const report = sanitizeAssistantDiscoveryReport({ assistants, checkedAt }, FALLBACK_CHECKED_AT);
        assertReportSchema(report);
        const wire = JSON.stringify(report);
        assert.equal(wire.includes(secret), false);
        assert.equal(wire.includes(hostPath), false);
        assert.equal(CONTROL_RE.test(wire), false);
        assert.ok(wire.length < 1200);
        assert.equal(wire.includes("extra"), false);
      }
    ),
    { seed: propertySeed(62), numRuns: PROPERTY_RUNS }
  );
});
