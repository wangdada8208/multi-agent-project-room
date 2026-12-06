import assert from "node:assert/strict";
import test from "node:test";
import * as fc from "fast-check";
import { redactSensitiveText } from "../diagnostics.ts";
import { hexText, PROPERTY_RUNS, propertySeed, unicodeText } from "./propertyTestUtils.ts";

const sensitiveQueryKey = fc.constantFrom(
  "token",
  "access_token",
  "helperToken",
  "agentToken",
  "api_key",
  "password"
);

test("property: diagnostic redaction never exposes bearer JWTs, raw hex tokens, URL secrets, helper tokens, or home paths", () => {
  fc.assert(
    fc.property(
      unicodeText(0, 16),
      hexText(64),
      fc.tuple(hexText(24), hexText(24), hexText(24)),
      sensitiveQueryKey,
      hexText(32),
      hexText(18),
      hexText(6),
      unicodeText(0, 16),
      (before, rawHex, jwtParts, queryKey, querySecret, helperPart, homeSuffix, after) => {
        const jwt = `eyJ${jwtParts[0]}.${jwtParts[1]}.${jwtParts[2]}`;
        const helperToken = `mhp_${helperPart}.${helperPart}`;
        const home = `/home/u${homeSuffix}`;
        const input = [
          before,
          rawHex,
          `Bearer ${jwt}`,
          `https://hub.example/callback?${queryKey}=${querySecret}&ok=1`,
          helperToken,
          `${home}/state/diagnostic.jsonl`,
          after,
        ].join(" ");
        const out = redactSensitiveText(input, { HOME: home });
        for (const forbidden of [rawHex, jwt, querySecret, helperToken, home]) {
          assert.equal(out.includes(forbidden), false, `unredacted diagnostic secret: ${forbidden}`);
        }
      }
    ),
    { seed: propertySeed(87), numRuns: PROPERTY_RUNS }
  );
});
