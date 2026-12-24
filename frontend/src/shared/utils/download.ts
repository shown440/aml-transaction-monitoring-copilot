/**
 * Saving bytes the API returned, and checking they are the bytes it sent.
 *
 * Shared because two features download documents — produced filings and
 * case attachments — and both need the same two things: the browser's own
 * save dialog, and a digest comparison against the header the route sent.
 * A second copy of either would be a second place for the comparison to
 * be dropped.
 */

/** SHA-256 of a blob, as lowercase hex, via the platform's own digest. */
export async function sha256Hex(blob: Blob): Promise<string> {
  const digest = await crypto.subtle.digest("SHA-256", await blob.arrayBuffer());
  return Array.from(new Uint8Array(digest))
    .map((byte) => byte.toString(16).padStart(2, "0"))
    .join("");
}

/** Trigger the browser's own save dialog, then release the object URL. */
export function saveBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  URL.revokeObjectURL(url);
}

/**
 * What a verified download reports back to the screen.
 *
 * `checked` is reported separately from `verified` because the digest
 * header is only readable if the API exposes it to this origin. Treating
 * an absent header as a pass would make the check succeed on every
 * download while verifying nothing at all — the failure mode nobody
 * notices — so each caller states which of the two it is looking at.
 */
export interface DownloadOutcome {
  readonly filename: string;
  /** False only on a real mismatch; the file is then not saved. */
  readonly verified: boolean;
  /** False when the response carried no checksum to check against. */
  readonly checked: boolean;
}
