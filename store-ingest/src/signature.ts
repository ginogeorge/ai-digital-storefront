import { createHmac, timingSafeEqual } from "node:crypto";
import { reject } from "./errors.ts";

/** Requests older or newer than this many seconds are refused (replay window). */
export const MAX_SKEW_SECONDS = 300;

/** Key ring: key id -> shared secret. Several keys can be live at once, which makes rotation painless. */
export type KeyRing = Record<string, string>;

export interface SignatureHeaders {
  /** Unix time in seconds, as a decimal string. */
  timestamp: string | null | undefined;
  /** "v1=<64 hex chars>" */
  signature: string | null | undefined;
  /** Which key in the ring signed the request. */
  keyId: string | null | undefined;
}

const TIMESTAMP_RE = /^\d{1,12}$/;
const SIGNATURE_RE = /^v1=([0-9a-f]{64})$/;

/** HMAC-SHA256 over `${timestamp}.${rawBody}`, lowercase hex. Binding the timestamp stops a captured body being replayed later. */
export function computeSignature(secret: string, timestamp: string, rawBody: Uint8Array): string {
  return createHmac("sha256", secret).update(`${timestamp}.`).update(rawBody).digest("hex");
}

/** Client side: produce the headers for a request body. */
export function signRequest(
  keyId: string,
  secret: string,
  rawBody: Uint8Array,
  nowSeconds: number = Math.floor(Date.now() / 1000),
): Required<SignatureHeaders> {
  const timestamp = String(nowSeconds);
  return { timestamp, keyId, signature: `v1=${computeSignature(secret, timestamp, rawBody)}` };
}

/**
 * Server side: check the timestamp window, look the key up by id, and compare
 * signatures in constant time. Returns the id of the key that verified.
 * Error details stay generic so a caller cannot tell which check failed.
 */
export function verifySignature(
  rawBody: Uint8Array,
  headers: SignatureHeaders,
  keys: KeyRing,
  nowSeconds: number = Math.floor(Date.now() / 1000),
  maxSkewSeconds: number = MAX_SKEW_SECONDS,
): string {
  const { timestamp, signature, keyId } = headers;

  if (!timestamp || !TIMESTAMP_RE.test(timestamp)) throw reject.unauthorized("missing or malformed timestamp");
  const skew = nowSeconds - Number(timestamp);
  if (Math.abs(skew) > maxSkewSeconds) throw reject.unauthorized(`timestamp outside window (skew ${skew}s)`);

  const match = signature ? SIGNATURE_RE.exec(signature) : null;
  if (!match) throw reject.unauthorized("missing or malformed signature");

  // Own-property lookup only, so a key id like "__proto__" cannot resolve to anything.
  const secret = keyId && Object.hasOwn(keys, keyId) ? keys[keyId] : undefined;
  if (secret === undefined) throw reject.unauthorized("unknown key id");

  const expected = Buffer.from(computeSignature(secret, timestamp, rawBody), "hex");
  const provided = Buffer.from(match[1], "hex");
  // Both are 32 bytes by construction (regex above), as timingSafeEqual requires.
  if (!timingSafeEqual(expected, provided)) throw reject.unauthorized("signature mismatch");
  return keyId as string;
}
