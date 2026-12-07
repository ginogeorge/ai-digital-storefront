import { test } from "node:test";
import assert from "node:assert/strict";
import { ingest } from "../src/ingest.ts";
import { signRequest } from "../src/signature.ts";
import {
  KEY_ID, SECRET, NOW, PNG, PDF, JPEG, STL_ASCII, stlBinary,
  assetMeta, validPayload, validFiles, makeRequest, makeDeps, FlakyStorage,
} from "./helpers.ts";

test("happy path: stores the product and every asset", async () => {
  const { deps, repo, storage } = makeDeps();
  const res = await ingest(makeRequest(), deps);
  assert.ok(res.ok);
  assert.equal(res.status, 201);
  assert.equal(res.replayed, false);
  assert.equal(res.body.sku, "SKU-001");
  assert.equal(res.body.assetCount, 2);
  assert.equal(repo.count, 1);
  assert.equal(storage.size, 2);
});

test("all four supported file types are accepted", async () => {
  const files = { "a.pdf": PDF, "b.png": PNG, "c.jpg": JPEG, "d.stl": STL_ASCII, "e.stl": stlBinary() };
  const payload = validPayload({
    assets: [
      assetMeta("DELIVERABLE", "a.pdf", "application/pdf", PDF),
      assetMeta("HERO", "b.png", "image/png", PNG),
      assetMeta("GALLERY", "c.jpg", "image/jpeg", JPEG),
      assetMeta("DELIVERABLE", "d.stl", "model/stl", STL_ASCII),
      assetMeta("DELIVERABLE", "e.stl", "model/stl", stlBinary()),
    ],
  });
  const { deps } = makeDeps();
  const res = await ingest(makeRequest(payload, { files }), deps);
  assert.ok(res.ok, JSON.stringify(res));
  assert.equal(res.ok && res.body.assetCount, 5);
});

test("bad signature is 401 and stores nothing", async () => {
  const { deps, repo, storage } = makeDeps();
  const req = makeRequest();
  req.headers.signature = "v1=" + "0".repeat(64);
  const res = await ingest(req, deps);
  assert.ok(!res.ok);
  assert.equal(res.status, 401);
  assert.equal(repo.count, 0);
  assert.equal(storage.size, 0);
});

test("body changed after signing is 401", async () => {
  const { deps } = makeDeps();
  const req = makeRequest();
  req.rawBody = Buffer.from(Buffer.from(req.rawBody).toString().replace("SKU-001", "SKU-999"));
  const res = await ingest(req, deps);
  assert.ok(!res.ok && res.status === 401);
});

test("expired timestamp is 401", async () => {
  const { deps, repo } = makeDeps();
  const res = await ingest(makeRequest(validPayload(), { signedAt: NOW - 301 }), deps);
  assert.ok(!res.ok);
  assert.equal(res.status, 401);
  assert.equal(repo.count, 0);
});

test("retry with the same key and body replays the first result without writing again", async () => {
  const { deps, repo, storage } = makeDeps();
  const first = await ingest(makeRequest(), deps);
  const second = await ingest(makeRequest(), deps);
  assert.ok(first.ok && second.ok);
  assert.equal(second.status, 200);
  assert.equal(second.replayed, true);
  assert.deepEqual(second.body, first.body);
  assert.equal(repo.count, 1);
  assert.equal(storage.size, 2);
});

test("same idempotency key with a different body is rejected", async () => {
  const { deps } = makeDeps();
  await ingest(makeRequest(), deps);
  const res = await ingest(makeRequest(validPayload({ title: "Another title" })), deps);
  assert.ok(!res.ok);
  assert.equal(res.status, 422);
});

test("missing or malformed idempotency key is 400", async () => {
  const { deps } = makeDeps();
  const req = makeRequest();
  req.headers.idempotencyKey = "short";
  const res = await ingest(req, deps);
  assert.ok(!res.ok && res.status === 400);
});

test("a replayed old request cannot sneak past the timestamp window", async () => {
  // Same key, same body, but the signature is now too old: refused before idempotency is consulted.
  const { deps } = makeDeps();
  await ingest(makeRequest(), deps);
  const late = { ...deps, nowSeconds: () => NOW + 1000 };
  const res = await ingest(makeRequest(), late);
  assert.ok(!res.ok && res.status === 401);
});

test("an older version is a 409 conflict, a newer one succeeds", async () => {
  const { deps } = makeDeps();
  await ingest(makeRequest(validPayload({ version: 2 }), { idempotencyKey: "idem-key-0002" }), deps);
  const stale = await ingest(makeRequest(validPayload({ version: 1 }), { idempotencyKey: "idem-key-0003" }), deps);
  assert.ok(!stale.ok && stale.status === 409);
  const newer = await ingest(makeRequest(validPayload({ version: 3 }), { idempotencyKey: "idem-key-0004" }), deps);
  assert.ok(newer.ok);
});

test("schema errors: 400 listing every problem with its path", async () => {
  const { deps, repo } = makeDeps();
  const bad = validPayload({ sku: "bad sku!", priceCents: 0, currency: "EUR", tags: "x", surprise: true });
  const res = await ingest(makeRequest(bad), deps);
  assert.ok(!res.ok);
  assert.equal(res.status, 400);
  const paths = res.issues.map((i) => i.path);
  for (const p of ["sku", "priceCents", "currency", "tags", "surprise"]) assert.ok(paths.includes(p), `missing issue for ${p}`);
  assert.equal(repo.count, 0);
});

test("a failed request does not burn the idempotency key", async () => {
  const { deps } = makeDeps();
  const bad = await ingest(makeRequest(validPayload({ priceCents: -1 })), deps);
  assert.ok(!bad.ok && bad.status === 400);
  // Fixed body, same key: allowed to go through.
  const fixed = await ingest(makeRequest(validPayload()), deps);
  assert.ok(fixed.ok && fixed.replayed === false);
});

test("malformed JSON is 400", async () => {
  const { deps } = makeDeps();
  const rawBody = Buffer.from("{not json");
  const req = { rawBody, headers: { ...signRequest(KEY_ID, SECRET, rawBody, NOW), idempotencyKey: "idem-key-0001" }, files: {} };
  const res = await ingest(req, deps);
  assert.ok(!res.ok && res.status === 400);
});

test("wrong file type: a PNG declared as PDF is 415 and stores nothing", async () => {
  const { deps, repo, storage } = makeDeps();
  const payload = validPayload({
    assets: [
      assetMeta("HERO", "cover.png", "image/png", PNG),
      assetMeta("DELIVERABLE", "planner.pdf", "application/pdf", PNG), // bytes are a PNG
    ],
  });
  const res = await ingest(makeRequest(payload, { files: { "cover.png": PNG, "planner.pdf": PNG } }), deps);
  assert.ok(!res.ok);
  assert.equal(res.status, 415);
  assert.match(res.issues[0].message, /declared pdf but content is png/);
  assert.equal(repo.count, 0);
  assert.equal(storage.size, 0);
});

test("random bytes with a .pdf name are rejected; a truncated binary STL too", async () => {
  const junk = Buffer.from("this is not a pdf at all");
  const truncatedStl = stlBinary(10).subarray(0, 200);
  const payload = validPayload({
    assets: [
      assetMeta("DELIVERABLE", "x.pdf", "application/pdf", junk),
      assetMeta("DELIVERABLE", "y.stl", "model/stl", truncatedStl),
    ],
  });
  const { deps } = makeDeps();
  const res = await ingest(makeRequest(payload, { files: { "x.pdf": junk, "y.stl": truncatedStl } }), deps);
  assert.ok(!res.ok && res.status === 415);
  assert.equal(res.issues.length, 2); // every bad asset is reported, not just the first
});

test("missing file, wrong size and wrong hash are 422 and nothing is stored", async () => {
  const { deps, repo, storage } = makeDeps();
  for (const files of [
    { "cover.png": PNG }, // planner.pdf missing
    { "cover.png": PNG, "planner.pdf": Buffer.concat([PDF, Buffer.from("x")]) }, // size differs
    { "cover.png": PNG, "planner.pdf": Buffer.from(PDF).fill(0x41, 20, 24) }, // same size, different hash
  ]) {
    const res = await ingest(makeRequest(validPayload(), { files, idempotencyKey: `idem-${Math.random().toString(36).slice(2)}` }), deps);
    assert.ok(!res.ok, "expected failure");
    assert.equal(res.status, 422);
  }
  assert.equal(repo.count, 0);
  assert.equal(storage.size, 0);
});

test("partial failure saves nothing: storage dies on the 2nd upload, the 1st is rolled back", async () => {
  const storage = new FlakyStorage(2);
  const { deps, repo } = makeDeps(storage);
  const res = await ingest(makeRequest(), deps);
  assert.ok(!res.ok);
  assert.equal(res.status, 500);
  assert.equal(res.error, "internal error"); // no internal detail leaks to the client
  assert.equal(repo.count, 0);
  assert.equal(storage.size, 0);
  assert.equal(await storage.has("SKU-001/v1/cover.png"), false);

  // The key was released, so the client can retry once storage is healthy.
  const retry = await ingest(makeRequest(), { ...deps, repo: makeDeps().repo });
  assert.ok(retry.ok);
});

test("uploads not declared in the payload are ignored, never stored", async () => {
  const { deps, storage } = makeDeps();
  const files = { ...validFiles(), "extra.pdf": PDF };
  const res = await ingest(makeRequest(validPayload(), { files }), deps);
  assert.ok(res.ok);
  assert.equal(storage.size, 2);
});
