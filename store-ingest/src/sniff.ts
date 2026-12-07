import type { AllowedMime } from "./schema.ts";

/** File types we recognise by content, never by file name or declared MIME alone. */
export type FileType = "pdf" | "png" | "jpeg" | "stl";

export const MIME_TO_TYPE: Record<AllowedMime, FileType> = {
  "application/pdf": "pdf",
  "image/png": "png",
  "image/jpeg": "jpeg",
  "model/stl": "stl",
};

const startsWith = (b: Uint8Array, magic: number[]): boolean =>
  b.length >= magic.length && magic.every((m, i) => b[i] === m);

/** Binary STL: 80-byte header, uint32 triangle count, then 50 bytes per triangle. Size must add up exactly. */
function isBinaryStl(b: Uint8Array): boolean {
  if (b.length < 84) return false;
  const triangles = new DataView(b.buffer, b.byteOffset, b.byteLength).getUint32(80, true);
  return triangles > 0 && b.length === 84 + triangles * 50;
}

/** ASCII STL: starts with "solid", has at least one "facet" and an "endsolid" near the end. */
function isAsciiStl(b: Uint8Array): boolean {
  if (b.length < 20 || !startsWith(b, [0x73, 0x6f, 0x6c, 0x69, 0x64])) return false; // "solid"
  const head = Buffer.from(b.subarray(0, 1024)).toString("latin1");
  const tail = Buffer.from(b.subarray(Math.max(0, b.length - 256))).toString("latin1");
  return /\bfacet\b/.test(head) && /\bendsolid\b/.test(tail);
}

/** Identify a file from its leading bytes. Returns null when nothing matches. */
export function sniffType(bytes: Uint8Array): FileType | null {
  if (startsWith(bytes, [0x25, 0x50, 0x44, 0x46, 0x2d])) return "pdf"; // %PDF-
  if (startsWith(bytes, [0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a])) return "png";
  if (startsWith(bytes, [0xff, 0xd8, 0xff])) return "jpeg";
  // Binary first: many binary STL headers also begin with the text "solid".
  if (isBinaryStl(bytes) || isAsciiStl(bytes)) return "stl";
  return null;
}

/** Result of comparing what the uploader claimed with what the bytes are. */
export function checkDeclaredType(mime: AllowedMime, bytes: Uint8Array): { ok: true } | { ok: false; reason: string } {
  const actual = sniffType(bytes);
  const expected = MIME_TO_TYPE[mime];
  if (actual === null) return { ok: false, reason: `content is not a recognised ${expected} file` };
  if (actual !== expected) return { ok: false, reason: `declared ${expected} but content is ${actual}` };
  return { ok: true };
}
