# store-ingest

A small, dependency-free TypeScript module showing how an automated storefront can accept product uploads from a pipeline **safely**, and hand buyers **expiring download links**. It runs directly on Node 24 (built-in type stripping): no build step, no packages.

It is a generic template. Hosts, key ids and secrets in the code and tests are placeholders.

## What it demonstrates

| Concern | Where | Idea |
|---|---|---|
| Who is calling? | `src/signature.ts` | HMAC-SHA256 over `timestamp.body`, key ring looked up by key id (rotation-friendly), constant-time compare, +/-300 s window |
| Same request twice? | `src/idempotency.ts` | One key per logical upload. Same key + same body replays the first result; same key + different body is rejected |
| Is the payload sane? | `src/schema.ts` | Hand-written strict validator (no unknown fields, size caps), reports every problem with its path |
| Is the file what it claims? | `src/sniff.ts` | Magic-byte check for PDF, PNG, JPEG and STL (ASCII and binary). A PNG renamed `.pdf` is refused |
| Does it all land or none? | `src/ingest.ts`, `src/repo.ts` | Every asset is checked before anything is stored; one `saveAll` call is all-or-nothing |
| Safe downloads | `src/grants.ts` | Random + HMAC token, only its sha256 stored, 7 days, 5 uses, atomic use counter, redirect to a 60 s presigned URL |

## The pipeline

```
request (raw body + headers + files)
   |
   1. verify signature      401  wrong key / bad MAC / outside the 300 s window
   2. idempotency begin     200 replay, 409 in progress, 422 key reused with other body
   3. parse + validate      400  every schema problem listed with its path
   4. check ALL assets      422 missing / wrong size / wrong sha256, 415 wrong file type
   5. repo.saveAll          409 stale version; any storage error rolls everything back
   v
201 { productId, sku, version, assetCount }
```

Design choices worth noting:

- **Sign the raw bytes.** The signature covers the exact body received, not re-serialised JSON, and includes the timestamp so a captured request cannot be replayed later.
- **Cheap, trust-establishing checks first.** Nothing is parsed or stored until the caller is authenticated.
- **Check everything, then write once.** Assets are verified (present, size, sha256, content type) up front, so a bad file never leaves a half-published product. `Repo.saveAll` is the only write; the in-memory version uploads blobs, commits the row last, and deletes already-uploaded blobs on failure. A SQL version would use one transaction plus blob cleanup.
- **A failed request does not burn its idempotency key.** The client can fix the body and retry with the same key. Only successes are replayed.
- **Errors are generic outward, specific inward.** Callers get `unauthorized`, not "timestamp skew 412s"; details go to the `log` hook.
- **Grants store hashes, not tokens.** A leaked table cannot be used to download files, and the embedded HMAC rejects forged tokens before any lookup. In SQL the "atomic consume" is a single `UPDATE ... WHERE uses < max_uses AND expires_at > now() RETURNING ...`.

## Layout

```
src/
  errors.ts       IngestError + HTTP-mapped helpers
  signature.ts    sign / verify, key ring, timestamp window
  idempotency.ts  store interface + in-memory implementation
  schema.ts       product payload validator
  sniff.ts        magic-byte file type detection
  repo.ts         Repo and Storage interfaces + in-memory versions
  ingest.ts       the pipeline
  grants.ts       download grants (create / redeem), URL signer interface
test/
  helpers.ts      fixtures, fixed clock, a storage that fails on demand
  *.test.ts       node:test suites
```

## Run the tests

Requires Node 24 or newer.

```sh
cd store-ingest
npm test
```

which runs `node --test "test/*.test.ts"` (the glob is needed: Node 24 treats a bare `test/` argument as a module path).

The suite covers: happy path, all four file types, bad signature, tampered body, expired timestamp, replay and idempotency (including key reuse with a different body), schema errors, wrong file type, missing/mismatched files, partial storage failure leaving nothing behind, version conflicts, grant expiry, grant use limit and forged tokens.

## Using it

```ts
import { ingest } from "./src/ingest.ts";
import { signRequest } from "./src/signature.ts";

// Client: sign the exact bytes you send.
const rawBody = Buffer.from(JSON.stringify(product));
const headers = { ...signRequest("key-2026-a", process.env.INGEST_SECRET!, rawBody), idempotencyKey: "upload-2026-0001" };

// Server: plug in your own Repo / IdempotencyStore for a real database and bucket.
const response = await ingest({ rawBody, headers, files }, { keys, repo, idempotency });
```

Grants:

```ts
const grants = new GrantService({ secret, store, signer }); // signer wraps your bucket's presigner
const { token } = grants.create("SKU-001/v1/planner.pdf");  // put in the receipt email
const result = grants.redeem(token);                         // { ok: true, url } -> HTTP 302 to url
```

## Not included (on purpose)

HTTP server, multipart parsing, real database and bucket adapters, rate limiting, secret loading. The interfaces (`Repo`, `Storage`, `IdempotencyStore`, `GrantStore`, `UrlSigner`) are the seams where those plug in.

## Editor support

`tsconfig.json` is optional and for editors only. Type-checking (`tsc --noEmit`) needs `@types/node`, which is intentionally not a dependency. All source uses erasable TypeScript syntax only (no enums, namespaces or parameter properties) and `.ts` import extensions, as Node's type stripping requires.
