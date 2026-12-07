import { reject } from "./errors.ts";
import type { Issue } from "./errors.ts";

// Wire contract for a product upload. Hand-written and strict: unknown keys are rejected,
// sizes are capped, and every problem is reported at once with its path.

export const MAX_ASSET_BYTES = 50 * 1024 * 1024;
export const ASSET_KINDS = ["HERO", "GALLERY", "DELIVERABLE"] as const;
export const ALLOWED_MIMES = ["application/pdf", "image/png", "image/jpeg", "model/stl"] as const;

export type AssetKind = (typeof ASSET_KINDS)[number];
export type AllowedMime = (typeof ALLOWED_MIMES)[number];

export interface AssetMeta {
  kind: AssetKind;
  filename: string;
  mime: AllowedMime;
  bytes: number;
  sha256: string;
}

export interface ProductPayload {
  sku: string;
  version: number;
  title: string;
  description: string;
  priceCents: number;
  currency: "USD";
  tags: string[];
  assets: AssetMeta[];
}

const SKU_RE = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/;
const FILENAME_RE = /^[A-Za-z0-9][A-Za-z0-9._ -]{0,199}$/; // no slashes: no path tricks
const SHA256_RE = /^[0-9a-f]{64}$/;

type Obj = Record<string, unknown>;

function isObject(v: unknown): v is Obj {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}

/** Collects issues instead of throwing on the first one. */
class Checker {
  issues: Issue[] = [];

  add(path: string, message: string): void {
    this.issues.push({ path, message });
  }

  noExtraKeys(obj: Obj, allowed: readonly string[], path: string): void {
    for (const key of Object.keys(obj)) {
      if (!allowed.includes(key)) this.add(path ? `${path}.${key}` : key, "unknown field");
    }
  }

  string(obj: Obj, key: string, path: string, opts: { min?: number; max: number; pattern?: RegExp }): string | undefined {
    const v = obj[key];
    const p = `${path}.${key}`.replace(/^\./, "");
    if (typeof v !== "string") return void this.add(p, "must be a string");
    const s = v.trim();
    if (s.length < (opts.min ?? 1)) return void this.add(p, `must be at least ${opts.min ?? 1} character(s)`);
    if (v.length > opts.max) return void this.add(p, `must be at most ${opts.max} characters`);
    if (opts.pattern && !opts.pattern.test(v)) return void this.add(p, "has an invalid format");
    return v;
  }

  int(obj: Obj, key: string, path: string, min: number, max: number): number | undefined {
    const v = obj[key];
    const p = `${path}.${key}`.replace(/^\./, "");
    if (typeof v !== "number" || !Number.isInteger(v)) return void this.add(p, "must be an integer");
    if (v < min || v > max) return void this.add(p, `must be between ${min} and ${max}`);
    return v;
  }
}

function checkAsset(c: Checker, raw: unknown, path: string): AssetMeta | undefined {
  if (!isObject(raw)) return void c.add(path, "must be an object");
  c.noExtraKeys(raw, ["kind", "filename", "mime", "bytes", "sha256"], path);

  const kind = raw.kind;
  if (typeof kind !== "string" || !(ASSET_KINDS as readonly string[]).includes(kind)) {
    c.add(`${path}.kind`, `must be one of ${ASSET_KINDS.join(", ")}`);
  }
  const mime = raw.mime;
  if (typeof mime !== "string" || !(ALLOWED_MIMES as readonly string[]).includes(mime)) {
    c.add(`${path}.mime`, `must be one of ${ALLOWED_MIMES.join(", ")}`);
  }
  const filename = c.string(raw, "filename", path, { max: 200, pattern: FILENAME_RE });
  const bytes = c.int(raw, "bytes", path, 1, MAX_ASSET_BYTES);
  const sha256 = c.string(raw, "sha256", path, { min: 64, max: 64, pattern: SHA256_RE });

  if (filename === undefined || bytes === undefined || sha256 === undefined) return undefined;
  return { kind: kind as AssetKind, filename, mime: mime as AllowedMime, bytes, sha256 };
}

/** Validate untrusted JSON. Throws a 400 IngestError listing every problem found. */
export function validateProduct(input: unknown): ProductPayload {
  const c = new Checker();
  if (!isObject(input)) throw reject.badRequest("payload must be a JSON object", [{ path: "", message: "must be an object" }]);

  c.noExtraKeys(input, ["sku", "version", "title", "description", "priceCents", "currency", "tags", "assets"], "");

  const sku = c.string(input, "sku", "", { max: 64, pattern: SKU_RE });
  const version = c.int(input, "version", "", 1, 2_147_483_647);
  const title = c.string(input, "title", "", { max: 200 });
  const description = typeof input.description === "string" && input.description.length <= 20_000
    ? input.description
    : void c.add("description", "must be a string of at most 20000 characters");
  const priceCents = c.int(input, "priceCents", "", 1, 1_000_000);
  if (input.currency !== "USD") c.add("currency", 'must be "USD"');

  const tags: string[] = [];
  if (!Array.isArray(input.tags)) c.add("tags", "must be an array");
  else {
    if (input.tags.length > 20) c.add("tags", "at most 20 tags");
    input.tags.forEach((t, i) => {
      if (typeof t !== "string" || t.trim().length < 1 || t.length > 40) c.add(`tags[${i}]`, "must be a string of 1 to 40 characters");
      else tags.push(t.trim());
    });
  }

  const assets: AssetMeta[] = [];
  if (!Array.isArray(input.assets)) c.add("assets", "must be an array");
  else {
    if (input.assets.length < 1 || input.assets.length > 20) c.add("assets", "must contain 1 to 20 assets");
    input.assets.forEach((a, i) => {
      const meta = checkAsset(c, a, `assets[${i}]`);
      if (meta) assets.push(meta);
    });
    const names = new Set<string>();
    for (const a of assets) {
      if (names.has(a.filename)) c.add("assets", `duplicate filename "${a.filename}"`);
      names.add(a.filename);
    }
    if (!assets.some((a) => a.kind === "DELIVERABLE")) c.add("assets", "needs at least one DELIVERABLE asset");
  }

  if (c.issues.length > 0) throw reject.badRequest(`${c.issues.length} validation issue(s)`, c.issues);
  return {
    sku: sku as string,
    version: version as number,
    title: (title as string).trim(),
    description: description as string,
    priceCents: priceCents as number,
    currency: "USD",
    tags,
    assets,
  };
}
