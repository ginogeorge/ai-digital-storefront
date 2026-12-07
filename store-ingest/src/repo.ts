import { reject } from "./errors.ts";
import type { AssetMeta, ProductPayload } from "./schema.ts";

/** Blob storage (an S3-compatible bucket in production). */
export interface Storage {
  put(key: string, bytes: Uint8Array): Promise<void>;
  delete(key: string): Promise<void>;
  has(key: string): Promise<boolean>;
}

export interface AssetUpload {
  meta: AssetMeta;
  bytes: Uint8Array;
}

export interface SaveAllInput {
  product: ProductPayload;
  assets: AssetUpload[];
}

export interface SavedProduct {
  productId: string;
  sku: string;
  version: number;
  storageKeys: string[];
}

/**
 * Persistence boundary. `saveAll` is the ONLY write the pipeline makes, and it is
 * all-or-nothing: either the product row and every asset exist afterwards, or none do.
 * (A SQL implementation wraps the rows in one transaction and deletes already-uploaded
 * blobs if the transaction fails.)
 */
export interface Repo {
  saveAll(input: SaveAllInput): Promise<SavedProduct>;
}

export class InMemoryStorage implements Storage {
  #blobs = new Map<string, Uint8Array>();

  async put(key: string, bytes: Uint8Array): Promise<void> {
    this.#blobs.set(key, bytes.slice());
  }
  async delete(key: string): Promise<void> {
    this.#blobs.delete(key);
  }
  async has(key: string): Promise<boolean> {
    return this.#blobs.has(key);
  }
  get size(): number {
    return this.#blobs.size;
  }
}

/**
 * Reference implementation for tests. Blobs are written first and the product row is
 * committed last, so a failure part-way leaves nothing visible; blobs written so far
 * are removed (compensation) before the error is re-thrown.
 */
export class InMemoryRepo implements Repo {
  #storage: Storage;
  #products = new Map<string, SavedProduct>();
  #nextId = 1;

  constructor(storage: Storage) {
    this.#storage = storage;
  }

  async saveAll({ product, assets }: SaveAllInput): Promise<SavedProduct> {
    const current = this.#products.get(product.sku);
    if (current && product.version <= current.version) {
      throw reject.conflict(`version ${product.version} is not newer than stored version ${current.version}`);
    }

    const written: string[] = [];
    try {
      for (const { meta, bytes } of assets) {
        const key = `${product.sku}/v${product.version}/${meta.filename}`;
        await this.#storage.put(key, bytes);
        written.push(key);
      }
    } catch (err) {
      await Promise.allSettled(written.map((k) => this.#storage.delete(k)));
      throw err;
    }

    const saved: SavedProduct = {
      productId: current?.productId ?? `prod_${this.#nextId++}`,
      sku: product.sku,
      version: product.version,
      storageKeys: written,
    };
    this.#products.set(product.sku, saved);
    return saved;
  }

  get(sku: string): SavedProduct | undefined {
    return this.#products.get(sku);
  }
  get count(): number {
    return this.#products.size;
  }
}
