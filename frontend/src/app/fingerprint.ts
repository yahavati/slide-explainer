/**
 * The file's SHA-256 as 64 hex characters: the same as Python's hashlib.sha256(data).hexdigest().
 *
 * Computed in the browser with Web Crypto (crypto.subtle, built into every browser), so the
 * server can check its cache before the file is uploaded. async: reading and hashing take time,
 * so this returns a Promise (a result that arrives later) instead of freezing the page.
 */
export async function sha256(file: Blob): Promise<string> {
  const digest = await crypto.subtle.digest('SHA-256', await file.arrayBuffer());
  // 32 bytes -> 64 hex characters, each byte as two digits (0x0a -> "0a")
  return Array.from(new Uint8Array(digest), (b) => b.toString(16).padStart(2, '0')).join('');
}
