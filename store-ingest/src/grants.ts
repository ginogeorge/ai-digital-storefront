import { createHash, createHmac, randomBytes, timingSafeEqual } from "node:crypto";

// Download grants: a buyer receives an opaque token; redeeming it (a limited number of
// times, for a limited time) redirects them to a short-lived presigned URL.
//
//   token = base64url(32 random bytes) + "." + base64url(HMAC(secret, random part))
//
// The HMAC lets the server reject forged tokens without touching the database.
// Only sha256(token) is stored, so a leaked database cannot be used to download files.

export const GRANT_TTL_MS = 7 * 24 * 60 * 60 * 1000; // 7 days
export const GRANT_MAX_USES = 5;
export const PRESIGNED_URL_TTL_SECONDS = 60;

/** Produces a short-lived URL for an object. In production this wraps your bucket's presigner. */
export interface UrlSigner {
  presign(objectKey: string, ttlSeconds: number): string;
}

/** Placeholder signer: builds an example URL with an HMAC so the shape looks real. Not a real storage signature. */
export class PlaceholderUrlSigner implements UrlSigner {
  #secret: string;
  #now: () => number;

  constructor(secret: string, now: () => number = Date.now) {
    this.#secret = secret;
    this.#now = now;
  }

  presign(objectKey: string, ttlSeconds: number): string {
    const expires = Math.floor(this.#now() / 1000) + ttlSeconds;
    const sig = createHmac("sha256", this.#secret).update(`${objectKey}\n${expires}`).digest("hex");
    return `https://files.store.example.com/${encodeURI(objectKey)}?expires=${expires}&sig=${sig}`;
  }
}

export interface GrantRecord {
  tokenHash: string; // sha256 hex of the token; the token itself is never stored
  objectKey: string;
  expiresAt: number; // ms
  maxUses: number;
  uses: number;
}

export type ConsumeOutcome =
  | { ok: true; objectKey: string; usesLeft: number }
  | { ok: false; reason: "not_found" | "expired" | "exhausted" };

export interface GrantStore {
  insert(record: GrantRecord): void;
  /**
   * Atomically check expiry and the use counter, and increment it.
   * In SQL this is one statement:
   *   UPDATE grants SET uses = uses + 1
   *   WHERE token_hash = $1 AND uses < max_uses AND expires_at > now() RETURNING object_key
   * so two simultaneous downloads can never both take the last use.
   */
  consume(tokenHash: string, nowMs: number): ConsumeOutcome;
}

export class InMemoryGrantStore implements GrantStore {
  #records = new Map<string, GrantRecord>();

  insert(record: GrantRecord): void {
    this.#records.set(record.tokenHash, { ...record });
  }

  // Synchronous, so check-and-increment cannot interleave with another call.
  consume(tokenHash: string, nowMs: number): ConsumeOutcome {
    const r = this.#records.get(tokenHash);
    if (!r) return { ok: false, reason: "not_found" };
    if (r.expiresAt <= nowMs) return { ok: false, reason: "expired" };
    if (r.uses >= r.maxUses) return { ok: false, reason: "exhausted" };
    r.uses += 1;
    return { ok: true, objectKey: r.objectKey, usesLeft: r.maxUses - r.uses };
  }

  /** Test helper: what is actually stored. */
  all(): GrantRecord[] {
    return [...this.#records.values()];
  }
}

export type RedeemResult =
  | { ok: true; url: string; usesLeft: number }
  | { ok: false; reason: "invalid" | "not_found" | "expired" | "exhausted" };

export interface GrantServiceOptions {
  /** Secret for token HMACs. Load it from your secret manager, never from source. */
  secret: string;
  store: GrantStore;
  signer: UrlSigner;
  now?: () => number;
  ttlMs?: number;
  maxUses?: number;
}

const b64url = (b: Uint8Array): string => Buffer.from(b).toString("base64url");
const sha256Hex = (s: string): string => createHash("sha256").update(s).digest("hex");

export class GrantService {
  #secret: string;
  #store: GrantStore;
  #signer: UrlSigner;
  #now: () => number;
  #ttlMs: number;
  #maxUses: number;

  constructor(options: GrantServiceOptions) {
    this.#secret = options.secret;
    this.#store = options.store;
    this.#signer = options.signer;
    this.#now = options.now ?? Date.now;
    this.#ttlMs = options.ttlMs ?? GRANT_TTL_MS;
    this.#maxUses = options.maxUses ?? GRANT_MAX_USES;
  }

  #mac(randomPart: string): string {
    return b64url(createHmac("sha256", this.#secret).update(randomPart).digest());
  }

  /** Issue a grant for an object. Returns the token (shown once, e.g. in the receipt email). */
  create(objectKey: string): { token: string; expiresAt: number } {
    const randomPart = b64url(randomBytes(32));
    const token = `${randomPart}.${this.#mac(randomPart)}`;
    const expiresAt = this.#now() + this.#ttlMs;
    this.#store.insert({ tokenHash: sha256Hex(token), objectKey, expiresAt, maxUses: this.#maxUses, uses: 0 });
    return { token, expiresAt };
  }

  /** Redeem a token: verify it, spend one use, and return a short-lived presigned URL. */
  redeem(token: string): RedeemResult {
    const [randomPart, mac, ...rest] = token.split(".");
    if (!randomPart || !mac || rest.length > 0) return { ok: false, reason: "invalid" };

    // Reject forged tokens before any store lookup. Constant-time compare on equal-length buffers.
    const expected = Buffer.from(this.#mac(randomPart));
    const given = Buffer.from(mac);
    if (expected.length !== given.length || !timingSafeEqual(expected, given)) return { ok: false, reason: "invalid" };

    const outcome = this.#store.consume(sha256Hex(token), this.#now());
    if (!outcome.ok) return outcome;
    return { ok: true, url: this.#signer.presign(outcome.objectKey, PRESIGNED_URL_TTL_SECONDS), usesLeft: outcome.usesLeft };
  }
}
