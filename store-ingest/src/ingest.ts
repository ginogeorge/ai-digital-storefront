import { IngestError, reject } from "./errors.ts";
import type { Issue } from "./errors.ts";
import { fingerprintOf } from "./idempotency.ts";
import type { IdempotencyStore } from "./idempotency.ts";
import { validateProduct } from "./schema.ts";
import type { AssetMeta } from "./schema.ts";
import type { Repo, AssetUpload, SavedProduct } from "./repo.ts";
import { verifySignature, MAX_SKEW_SECONDS } from "./signature.ts";
import type { KeyRing } from "./signature.ts";
import { checkDeclaredType } from "./sniff.ts";
import { createHash } from "node:crypto";

export interface IngestRequest {
  /** Exact bytes received; the signature covers these, so never re-serialise the JSON. */
  rawBody: Uint8Array;
  headers: {
    timestamp?: string | null;
    signature?: string | null;
    keyId?: string | null;
    idempotencyKey?: string | null;
  };
  /** Uploaded files keyed by the filename declared in the payload (like multipart parts). */
  files: Record<string, Uint8Array>;
}

export interface IngestSuccess {
  productId: string;
  sku: string;
  version: number;
  assetCount: number;
}

export type IngestResponse =
  | { ok: true; status: 201 | 200; replayed: boolean; body: IngestSuccess }
  | { ok: false; status: number; error: string; issues: Issue[] };

export interface IngestDeps {
  keys: KeyRing;
  repo: Repo;
  idempotency: IdempotencyStore<IngestSuccess>;
  /** Injectable clock (seconds) so tests do not depend on wall time. */
  nowSeconds?: () => number;
  maxSkewSeconds?: number;
  /** Server-side log hook. Receives detail that must never reach the client. */
  log?: (message: string) => void;
}

const IDEMPOTENCY_KEY_RE = /^[A-Za-z0-9_.:-]{8,128}$/;

/**
 * The ingest pipeline. Order matters, cheapest and most trust-establishing checks first:
 *   1. verify signature  (who is calling, and is this request fresh?)
 *   2. idempotency       (have we already done exactly this?)
 *   3. parse + validate  (is the payload well formed?)
 *   4. check ALL assets  (present, right size, right hash, right file type)
 *   5. repo.saveAll      (one all-or-nothing write)
 * Nothing is stored before step 5, so any earlier failure leaves no trace.
 */
export async function ingest(req: IngestRequest, deps: IngestDeps): Promise<IngestResponse> {
  const now = deps.nowSeconds ?? (() => Math.floor(Date.now() / 1000));
  let reservedKey: string | null = null;

  try {
    // 1. Signature
    verifySignature(req.rawBody, req.headers, deps.keys, now(), deps.maxSkewSeconds ?? MAX_SKEW_SECONDS);

    // 2. Idempotency
    const key = req.headers.idempotencyKey;
    if (!key || !IDEMPOTENCY_KEY_RE.test(key)) throw reject.badRequest("missing or malformed idempotency key");
    const begun = deps.idempotency.begin(key, fingerprintOf(req.rawBody));
    if (begun.state === "replay") return { ok: true, status: 200, replayed: true, body: begun.result };
    if (begun.state === "in_flight") throw reject.conflict("request with this idempotency key is still in progress");
    if (begun.state === "mismatch") throw reject.unprocessable("idempotency key reused with a different body");
    reservedKey = key;

    // 3. Parse and validate
    let json: unknown;
    try {
      json = JSON.parse(Buffer.from(req.rawBody).toString("utf8"));
    } catch {
      throw reject.badRequest("body is not valid JSON");
    }
    const product = validateProduct(json);

    // 4. Check every asset before anything is stored
    const uploads = checkAssets(product.assets, req.files);

    // 5. Single all-or-nothing write
    const saved: SavedProduct = await deps.repo.saveAll({ product, assets: uploads });

    const body: IngestSuccess = {
      productId: saved.productId,
      sku: saved.sku,
      version: saved.version,
      assetCount: saved.storageKeys.length,
    };
    deps.idempotency.complete(key, body);
    return { ok: true, status: 201, replayed: false, body };
  } catch (err) {
    // Free the key so the client can fix the request and retry with the same key.
    if (reservedKey) deps.idempotency.abandon(reservedKey);

    if (err instanceof IngestError) {
      deps.log?.(`ingest rejected ${err.status}: ${err.message}`);
      return { ok: false, status: err.status, error: err.publicMessage, issues: err.issues };
    }
    deps.log?.(`ingest failed: ${err instanceof Error ? err.message : String(err)}`);
    return { ok: false, status: 500, error: "internal error", issues: [] };
  }
}

/** Compare each declared asset with the bytes actually uploaded. Reports every problem, not just the first. */
function checkAssets(declared: AssetMeta[], files: Record<string, Uint8Array>): AssetUpload[] {
  const problems: Issue[] = [];
  const uploads: AssetUpload[] = [];
  let typeMismatch = false;

  declared.forEach((meta, i) => {
    const path = `assets[${i}]`;
    const bytes = Object.hasOwn(files, meta.filename) ? files[meta.filename] : undefined;
    if (!bytes) return void problems.push({ path, message: `no uploaded file named "${meta.filename}"` });
    if (bytes.length !== meta.bytes) {
      return void problems.push({ path, message: `size is ${bytes.length}, declared ${meta.bytes}` });
    }
    if (createHash("sha256").update(bytes).digest("hex") !== meta.sha256) {
      return void problems.push({ path, message: "sha256 does not match the declared value" });
    }
    const type = checkDeclaredType(meta.mime, bytes);
    if (!type.ok) {
      typeMismatch = true;
      return void problems.push({ path, message: type.reason });
    }
    uploads.push({ meta, bytes });
  });

  if (problems.length > 0) {
    const detail = `${problems.length} asset problem(s)`;
    throw typeMismatch ? reject.unsupported(detail, problems) : reject.unprocessable(detail, problems);
  }
  return uploads;
}
