import { existsSync, mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import path from "node:path";

// User uploads (avatars, attachments) on local disk under UPLOAD_DIR. A key is a relative path
// such as "avatars/1.png"; its public URL is /uploads/<key>.
const root = () => process.env.UPLOAD_DIR ?? "data/uploads";
const fileOf = (key: string) => path.join(root(), key);

export function putFile(key: string, bytes: Uint8Array): string {
  mkdirSync(path.dirname(fileOf(key)), { recursive: true });
  writeFileSync(fileOf(key), bytes);
  return `/uploads/${key}`;
}

export function readFile(key: string): Buffer | null {
  return existsSync(fileOf(key)) ? readFileSync(fileOf(key)) : null;
}

export function removeFile(key: string): void {
  rmSync(fileOf(key), { force: true });
}

// The key behind a public URL from putFile, or null for any other URL.
export function keyFromUrl(url: string): string | null {
  return url.startsWith("/uploads/") ? url.slice("/uploads/".length) : null;
}
