import { createHash } from "node:crypto";

/**
 * Outcome of trying to start work for an idempotency key.
 *  - new:       first time we see this key; the caller now owns it and must complete() or abandon().
 *  - replay:    this exact request already succeeded; return the stored result unchanged.
 *  - in_flight: the same request is still being processed elsewhere.
 *  - mismatch:  the key was used before with a different body (client bug or tampering).
 */
export type BeginOutcome<R> =
  | { state: "new" }
  | { state: "replay"; result: R }
  | { state: "in_flight" }
  | { state: "mismatch" };

export interface IdempotencyStore<R = unknown> {
  begin(key: string, fingerprint: string): BeginOutcome<R>;
  /** Record the final result so later retries replay it. */
  complete(key: string, result: R): void;
  /** Give the key back after a failure so the client can retry (possibly with a corrected body). */
  abandon(key: string): void;
}

/** Stable fingerprint of a request body. */
export function fingerprintOf(rawBody: Uint8Array): string {
  return createHash("sha256").update(rawBody).digest("hex");
}

interface Entry<R> {
  fingerprint: string;
  result?: R;
  expiresAt: number;
}

/**
 * In-memory store, fine for tests and single-process demos.
 * A production version is one table with a unique index on the key:
 * INSERT ... ON CONFLICT DO NOTHING decides who owns the key.
 */
export class InMemoryIdempotencyStore<R = unknown> implements IdempotencyStore<R> {
  #entries = new Map<string, Entry<R>>();
  #ttlMs: number;
  #now: () => number;

  constructor(options: { ttlMs?: number; now?: () => number } = {}) {
    this.#ttlMs = options.ttlMs ?? 24 * 60 * 60 * 1000;
    this.#now = options.now ?? Date.now;
  }

  begin(key: string, fingerprint: string): BeginOutcome<R> {
    const existing = this.#entries.get(key);
    if (existing && existing.expiresAt <= this.#now()) this.#entries.delete(key);

    const live = this.#entries.get(key);
    if (!live) {
      this.#entries.set(key, { fingerprint, expiresAt: this.#now() + this.#ttlMs });
      return { state: "new" };
    }
    if (live.fingerprint !== fingerprint) return { state: "mismatch" };
    if (live.result === undefined) return { state: "in_flight" };
    return { state: "replay", result: live.result };
  }

  complete(key: string, result: R): void {
    const entry = this.#entries.get(key);
    if (entry) entry.result = result;
  }

  abandon(key: string): void {
    const entry = this.#entries.get(key);
    // Only drop unfinished reservations; a completed result must keep replaying.
    if (entry && entry.result === undefined) this.#entries.delete(key);
  }
}
