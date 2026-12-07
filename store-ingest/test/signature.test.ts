import { test } from "node:test";
import assert from "node:assert/strict";
import { signRequest, verifySignature, computeSignature } from "../src/signature.ts";
import { IngestError } from "../src/errors.ts";
import { KEYS, KEY_ID, SECRET, NOW } from "./helpers.ts";

const body = Buffer.from('{"hello":"world"}');

test("a signed request verifies and returns the key id", () => {
  const h = signRequest(KEY_ID, SECRET, body, NOW);
  assert.equal(verifySignature(body, h, KEYS, NOW), KEY_ID);
});

test("a second key in the ring verifies too (rotation)", () => {
  const h = signRequest("key-2026-b", KEYS["key-2026-b"], body, NOW);
  assert.equal(verifySignature(body, h, KEYS, NOW), "key-2026-b");
});

test("tampered body, wrong secret, unknown key id and bad format are all 401", () => {
  const good = signRequest(KEY_ID, SECRET, body, NOW);
  const cases = [
    () => verifySignature(Buffer.from('{"hello":"WORLD"}'), good, KEYS, NOW),
    () => verifySignature(body, signRequest(KEY_ID, "wrong-secret", body, NOW), KEYS, NOW),
    () => verifySignature(body, { ...good, keyId: "key-unknown" }, KEYS, NOW),
    () => verifySignature(body, { ...good, keyId: "__proto__" }, KEYS, NOW),
    () => verifySignature(body, { ...good, signature: "v1=abc" }, KEYS, NOW),
    () => verifySignature(body, { ...good, signature: null }, KEYS, NOW),
    () => verifySignature(body, { ...good, timestamp: "yesterday" }, KEYS, NOW),
  ];
  for (const run of cases) {
    assert.throws(run, (e: unknown) => e instanceof IngestError && e.status === 401);
  }
});

test("timestamp window is +/-300 seconds, inclusive", () => {
  for (const offset of [-300, 300]) {
    const h = signRequest(KEY_ID, SECRET, body, NOW + offset);
    assert.equal(verifySignature(body, h, KEYS, NOW), KEY_ID);
  }
  for (const offset of [-301, 301]) {
    const h = signRequest(KEY_ID, SECRET, body, NOW + offset);
    assert.throws(() => verifySignature(body, h, KEYS, NOW), (e: unknown) => e instanceof IngestError && e.status === 401);
  }
});

test("the timestamp is part of the signed message", () => {
  // Same body and secret, different timestamp, must give a different signature.
  assert.notEqual(computeSignature(SECRET, "100", body), computeSignature(SECRET, "101", body));
});
