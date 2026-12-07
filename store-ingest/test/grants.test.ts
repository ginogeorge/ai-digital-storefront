import { test } from "node:test";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { GrantService, InMemoryGrantStore, PlaceholderUrlSigner, GRANT_TTL_MS, GRANT_MAX_USES } from "../src/grants.ts";

const SECRET = "test-grant-secret-not-real";
const DAY = 24 * 60 * 60 * 1000;

function setup() {
  let now = 1_800_000_000_000;
  const store = new InMemoryGrantStore();
  const clock = () => now;
  const service = new GrantService({ secret: SECRET, store, signer: new PlaceholderUrlSigner(SECRET, clock), now: clock });
  return { service, store, advance: (ms: number) => void (now += ms) };
}

test("defaults are 7 days and 5 uses", () => {
  assert.equal(GRANT_TTL_MS, 7 * DAY);
  assert.equal(GRANT_MAX_USES, 5);
});

test("create then redeem returns a presigned URL for the object", () => {
  const { service } = setup();
  const { token } = service.create("SKU-001/v1/planner.pdf");
  const res = service.redeem(token);
  assert.ok(res.ok);
  assert.match(res.url, /^https:\/\/files\.store\.example\.com\/SKU-001\/v1\/planner\.pdf\?expires=\d+&sig=[0-9a-f]{64}$/);
  assert.equal(res.usesLeft, 4);
});

test("only the sha256 of the token is stored", () => {
  const { service, store } = setup();
  const { token } = service.create("SKU-001/v1/planner.pdf");
  const [record] = store.all();
  assert.equal(record.tokenHash, createHash("sha256").update(token).digest("hex"));
  assert.ok(!JSON.stringify(store.all()).includes(token));
});

test("use limit: the 5th redeem works, the 6th is refused", () => {
  const { service } = setup();
  const { token } = service.create("k");
  for (let i = 1; i <= 5; i++) assert.ok(service.redeem(token).ok, `use ${i}`);
  const sixth = service.redeem(token);
  assert.ok(!sixth.ok);
  assert.equal(sixth.reason, "exhausted");
});

test("expiry: valid just before 7 days, refused at 7 days", () => {
  const { service, advance } = setup();
  const { token } = service.create("k");
  advance(7 * DAY - 1);
  assert.ok(service.redeem(token).ok);
  advance(1);
  const res = service.redeem(token);
  assert.ok(!res.ok);
  assert.equal(res.reason, "expired");
});

test("an expired grant does not spend a use", () => {
  const { service, store, advance } = setup();
  const { token } = service.create("k");
  advance(8 * DAY);
  service.redeem(token);
  assert.equal(store.all()[0].uses, 0);
});

test("forged, truncated and unknown tokens are refused", () => {
  const { service, store } = setup();
  const { token } = service.create("k");
  const [rand] = token.split(".");
  for (const bad of ["", "abc", `${rand}.`, `${rand}.AAAA`, `${rand}.${"A".repeat(43)}`, token + ".extra"]) {
    const res = service.redeem(bad);
    assert.ok(!res.ok, `should refuse "${bad}"`);
    assert.equal(res.reason, "invalid");
  }
  // A well-formed token minted with another secret passes shape checks but fails the HMAC.
  const other = new GrantService({ secret: "different", store: new InMemoryGrantStore(), signer: new PlaceholderUrlSigner("x") });
  assert.equal((service.redeem(other.create("k").token) as { reason: string }).reason, "invalid");
  assert.equal(store.all()[0].uses, 0);
});

test("a validly signed token the store has never seen is not_found", () => {
  const { service } = setup();
  const sibling = new GrantService({ secret: SECRET, store: new InMemoryGrantStore(), signer: new PlaceholderUrlSigner(SECRET) });
  const res = service.redeem(sibling.create("k").token);
  assert.ok(!res.ok);
  assert.equal(res.reason, "not_found");
});

test("each grant has its own counter", () => {
  const { service } = setup();
  const a = service.create("a");
  const b = service.create("b");
  for (let i = 0; i < 5; i++) service.redeem(a.token);
  assert.ok(!service.redeem(a.token).ok);
  assert.ok(service.redeem(b.token).ok);
});
