import assert from "node:assert/strict";
import test from "node:test";
import * as fc from "fast-check";
import { excerpt } from "../connectors/redact.ts";
import { hexText, PROPERTY_RUNS, propertySeed, stringOf, unicodeText } from "./propertyTestUtils.ts";

type SecretCase = {
  text: string;
  sensitiveParts: string[];
};

const tokenArb = hexText(24);
const privateKeyArb = hexText(64).map((hex) => `0x${hex}`);

const secretCaseArb: fc.Arbitrary<SecretCase> = fc.oneof(
  tokenArb.map((token) => ({
    text: `sk_live_${token}`,
    sensitiveParts: [`sk_live_${token}`],
  })),
  tokenArb.map((token) => ({
    text: `AIza${token}`,
    sensitiveParts: [`AIza${token}`],
  })),
  tokenArb.map((token) => ({
    text: `ghp_${token}`,
    sensitiveParts: [`ghp_${token}`],
  })),
  tokenArb.map((token) => ({
    text: `Bearer ${token}.${token}`,
    sensitiveParts: [`Bearer ${token}.${token}`, `${token}.${token}`],
  })),
  privateKeyArb.map((key) => ({
    text: key,
    sensitiveParts: [key],
  })),
  tokenArb.map((token) => ({
    text: `api_key=${token}`,
    sensitiveParts: [token],
  })),
  tokenArb.map((token) => ({
    text: `access_token: ${token}`,
    sensitiveParts: [token],
  })),
  tokenArb.map((token) => ({
    text: `"client_secret":"${token}"`,
    sensitiveParts: [token],
  })),
  tokenArb.map((token) => ({
    text: `password=${token}`,
    sensitiveParts: [token],
  })),
  tokenArb.map((token) => ({
    text: `password="shared ${token} secret"`,
    sensitiveParts: [token, "shared ", " secret"],
  })),
  tokenArb.map((token) => ({
    text: `sk-proj-${token.slice(0, 12)}_${token.slice(12)}`,
    sensitiveParts: [`sk-proj-${token.slice(0, 12)}_${token.slice(12)}`],
  })),
  tokenArb.map((token) => ({
    text: `https://user-${token}:pass-${token}@example.com/path`,
    sensitiveParts: [`user-${token}`, `pass-${token}`],
  }))
);

test("property: secrets embedded in arbitrary outbound excerpts never leave the local trust boundary", () => {
  fc.assert(
    fc.property(
      unicodeText(0, 24),
      secretCaseArb,
      unicodeText(0, 24),
      (before, secret, after) => {
        const input = `${before} ${secret.text} ${after}`;
        const output = excerpt(input, 500);
        assert.ok(output.length <= 500);
        for (const sensitive of secret.sensitiveParts) {
          assert.equal(output.includes(sensitive), false, `unredacted secret material: ${sensitive}`);
        }
      }
    ),
    { seed: propertySeed(7), numRuns: PROPERTY_RUNS }
  );
});

test("property: redaction still bounds arbitrary text and strips emails and phones", () => {
  const emailLocalArb = stringOf(fc.constantFrom(..."abcdefghijklmnopqrstuvwxyz0123456789._+-"), { minLength: 1, maxLength: 12 });
  const domainArb = stringOf(fc.constantFrom(..."abcdefghijklmnopqrstuvwxyz0123456789-"), { minLength: 1, maxLength: 10 });
  const phoneArb = fc.integer({ min: 13000000000, max: 19999999999 }).map(String);

  fc.assert(
    fc.property(
      unicodeText(0, 80),
      emailLocalArb,
      domainArb,
      phoneArb,
      (noise, emailLocal, domain, phone) => {
        const email = `${emailLocal}@${domain}.example`;
        const input = `${noise} ${email} ${phone}`;
        const output = excerpt(input, 160);
        assert.ok(output.length <= 160);
        assert.equal(output.includes(email), false);
        assert.equal(output.includes(phone), false);
      }
    ),
    { seed: propertySeed(8), numRuns: PROPERTY_RUNS }
  );
});
