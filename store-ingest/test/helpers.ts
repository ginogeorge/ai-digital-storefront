import { createHash } from "node:crypto";
import { signRequest } from "../src/signature.ts";
import { InMemoryIdempotencyStore } from "../src/idempotency.ts";
import { InMemoryRepo, InMemoryStorage } from "../src/repo.ts";
import type { Storage } from "../src/repo.ts";
import type { IngestDeps, IngestRequest, IngestSuccess } from "../src/ingest.ts";

export const NOW = 1_800_000_000; // fixed clock, seconds
export const KEY_ID = "key-2026-a";
export const SECRET = "test-secret-not-real-a";
export const KEYS = { [KEY_ID]: SECRET, "key-2026-b": "test-secret-not-real-b" };

export const sha256 = (b: Uint8Array): string => createHash("sha256").update(b).digest("hex");

// Minimal valid files for each supported type.
export const PDF = Buffer.from("%PDF-1.7\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n");
export const PNG = Buffer.concat([Buffer.from([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]), Buffer.alloc(32, 1)]);
export const JPEG = Buffer.concat([Buffer.from([0xff, 0xd8, 0xff, 0xe0]), Buffer.alloc(32, 2)]);
export const STL_ASCII = Buffer.from(
  "solid cube\n facet normal 0 0 1\n  outer loop\n   vertex 0 0 0\n   vertex 1 0 0\n   vertex 0 1 0\n  endloop\n endfacet\nendsolid cube\n",
);
export function stlBinary(triangles = 2): Buffer {
  const b = Buffer.alloc(84 + triangles * 50);
  b.write("binary stl header", 0);
  b.writeUInt32LE(triangles, 80);
  return b;
}

export function assetMeta(kind: string, filename: string, mime: string, bytes: Uint8Array) {
  return { kind, filename, mime, bytes: bytes.length, sha256: sha256(bytes) };
}

export function validPayload(overrides: Record<string, unknown> = {}) {
  return {
    sku: "SKU-001",
    version: 1,
    title: "Example printable planner",
    description: "A sample product used in tests.",
    priceCents: 500,
    currency: "USD",
    tags: ["planner", "printable"],
    assets: [
      assetMeta("HERO", "cover.png", "image/png", PNG),
      assetMeta("DELIVERABLE", "planner.pdf", "application/pdf", PDF),
    ],
    ...overrides,
  };
}

export const validFiles = (): Record<string, Uint8Array> => ({ "cover.png": PNG, "planner.pdf": PDF });

/** Build a correctly signed request. Pass `files` to override the uploaded bytes. */
export function makeRequest(
  payload: unknown = validPayload(),
  opts: { files?: Record<string, Uint8Array>; idempotencyKey?: string; signedAt?: number } = {},
): IngestRequest {
  const rawBody = Buffer.from(JSON.stringify(payload));
  const h = signRequest(KEY_ID, SECRET, rawBody, opts.signedAt ?? NOW);
  return {
    rawBody,
    headers: { ...h, idempotencyKey: opts.idempotencyKey ?? "idem-key-0001" },
    files: opts.files ?? validFiles(),
  };
}

/** Storage whose Nth put() fails, to simulate a partial failure. */
export class FlakyStorage extends InMemoryStorage implements Storage {
  #puts = 0;
  #failOn: number;
  constructor(failOnPut: number) {
    super();
    this.#failOn = failOnPut;
  }
  override async put(key: string, bytes: Uint8Array): Promise<void> {
    this.#puts += 1;
    if (this.#puts === this.#failOn) throw new Error("simulated storage outage");
    return super.put(key, bytes);
  }
}

export function makeDeps(storage: InMemoryStorage = new InMemoryStorage()) {
  const repo = new InMemoryRepo(storage);
  const deps: IngestDeps = {
    keys: KEYS,
    repo,
    idempotency: new InMemoryIdempotencyStore<IngestSuccess>({ now: () => NOW * 1000 }),
    nowSeconds: () => NOW,
  };
  return { deps, repo, storage };
}
