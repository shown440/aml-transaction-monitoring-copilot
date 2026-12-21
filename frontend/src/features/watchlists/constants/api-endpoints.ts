/**
 * Every URL the watchlist feature calls, relative to the API prefix.
 *
 * The screening endpoint is a `POST` although it mutates nothing. A
 * customer's name in a query string lands in every access log and proxy
 * cache between the browser and the database; a body keeps it out of
 * them.
 */

const BASE = "/watchlists";

export const WATCHLIST_ENDPOINTS = {
  lists: BASE,
  create: BASE,
  setEnabled: (code: string) => `${BASE}/${code}/enabled`,
  versions: (code: string) => `${BASE}/${code}/versions`,
  upload: (code: string) => `${BASE}/${code}/versions`,
  entries: (versionId: string) => `${BASE}/versions/${versionId}/entries`,
  activate: (versionId: string) => `${BASE}/versions/${versionId}/activate`,
  reject: (versionId: string) => `${BASE}/versions/${versionId}/reject`,
  screen: `${BASE}/screen`,
  exemptions: `${BASE}/exemptions`,
  approveExemption: (id: string) => `${BASE}/exemptions/${id}/approve`,
  revokeExemption: (id: string) => `${BASE}/exemptions/${id}/revoke`,
} as const;

/**
 * The server stores the reason on the audit entry and refuses a blank
 * one. Stated here too so the field is marked required in the form rather
 * than refused after submission.
 */
export const WATCHLIST_REASON_MIN_LENGTH = 8;
export const WATCHLIST_REASON_MAX_LENGTH = 500;

/** `char_length(reason) >= 8` is a CHECK constraint on the exemption. */
export const EXEMPTION_REASON_MIN_LENGTH = 8;

/** `GET /watchlists/versions/{id}/entries` caps `limit` at 200. */
export const ENTRY_PAGE_SIZE_MAX = 200;

/** Matching needs three characters; below that everything matches. */
export const NAME_TEST_MIN_LENGTH = 3;

/** Formats the parsers accept, for the upload control's `accept`. */
export const ACCEPTED_UPLOAD_TYPES = ".csv,.txt,.xml";
