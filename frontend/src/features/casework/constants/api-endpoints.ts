/**
 * Every URL the case-file feature calls, relative to the versioned prefix.
 *
 * Note what is absent: no delete and no edit. A note is retracted and a
 * document is withdrawn, and both keep their row — the backend has no
 * endpoint that removes either, which is what makes "a case file is
 * append-only" a property of the API rather than a convention of this
 * file.
 */

const BASE = "/cases";

export const CASE_ENDPOINTS = {
  /** Note kinds, document kinds and the accepted file types. */
  kinds: `${BASE}/kinds`,
  caseFile: (alertId: string) => `${BASE}/${alertId}`,
  notes: (alertId: string) => `${BASE}/${alertId}/notes`,
  retractNote: (noteId: string) => `${BASE}/notes/${noteId}/retract`,
  attachments: (alertId: string) => `${BASE}/${alertId}/attachments`,
  content: (attachmentId: string) => `${BASE}/attachments/${attachmentId}/content`,
  withdraw: (attachmentId: string) => `${BASE}/attachments/${attachmentId}/withdraw`,
} as const;

/** Mirrors the backend's `MIN_NOTE_LENGTH` / `MAX_NOTE_LENGTH`. */
export const NOTE_MIN_LENGTH = 15;
export const NOTE_MAX_LENGTH = 4000;

/**
 * Retracting a note and withdrawing a document both reverse a record, and
 * a reversal without a stated reason is indistinguishable from a
 * cover-up. Enforced in the API and in a database CHECK as well.
 */
export const REASON_MIN_LENGTH = 10;
export const REASON_MAX_LENGTH = 500;
