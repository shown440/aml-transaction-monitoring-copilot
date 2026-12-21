/**
 * Every URL the filing feature calls, relative to the API prefix.
 *
 * The export routes come in pairs on the same path. `POST` produces the
 * document and returns its metadata; `GET` returns the bytes and records
 * a separate audit entry. They are separate because producing a document
 * and reading one are different acts: the first happens once, the second
 * is what a supervisor asks about when a document leaves the building.
 */

const BASE = "/filings";

export const FILING_ENDPOINTS = {
  filings: BASE,
  draft: BASE,
  filing: (filingId: string) => `${BASE}/${filingId}`,
  submitForApproval: (filingId: string) => `${BASE}/${filingId}/submit-for-approval`,
  approve: (filingId: string) => `${BASE}/${filingId}/approve`,
  reject: (filingId: string) => `${BASE}/${filingId}/reject`,
  markSubmitted: (filingId: string) => `${BASE}/${filingId}/submitted`,
  export: (filingId: string, format: string) => `${BASE}/${filingId}/export/${format}`,
  fields: `${BASE}/fields`,
  templates: `${BASE}/templates`,
  setTemplateEnabled: (code: string) => `${BASE}/templates/${code}/enabled`,
  templateVersions: (code: string) => `${BASE}/templates/${code}/versions`,
  activateVersion: (versionId: string) => `${BASE}/templates/versions/${versionId}/activate`,
  rejectVersion: (versionId: string) => `${BASE}/templates/versions/${versionId}/reject`,
  preview: `${BASE}/templates/preview`,
  /** What has been reported and not answered. A literal path, and the
   *  backend declares it before `/{filing_id}` so it is reachable. */
  outstanding: `${BASE}/outstanding`,
  acknowledgements: (filingId: string) => `${BASE}/${filingId}/acknowledgements`,
} as const;

/**
 * The server refuses a shorter reason and records it on the audit entry.
 * Stated here too, so the field is marked required in the form rather
 * than refused after submission.
 */
export const FILING_REASON_MIN_LENGTH = 8;
export const FILING_REASON_MAX_LENGTH = 500;

/** `filings.regulator_ack_ref` is `VARCHAR(64)`. */
export const ACK_REF_MAX_LENGTH = 64;

/** The three formats, in the order the backend's enum declares them. */
export const EXPORT_FORMATS = ["xml", "csv", "pdf"] as const;

/** `MAX_FIELDS_PER_SECTION` in the backend's filing constants. */
export const MAX_TEMPLATE_FIELDS_PER_SECTION = 120;

/** Page sizes the PDF renderer knows. */
export const PDF_PAGE_SIZES = ["a4", "letter", "legal"] as const;

/** Delimiters the CSV renderer accepts. */
export const CSV_DELIMITERS = [",", ";", "\t", "|"] as const;

/**
 * The one source that is not a catalogue key.
 *
 * Mirrors `LITERAL_SOURCE` in the backend's template module. The
 * catalogue response carries it as well, and the editor uses the served
 * value — this constant is the fallback while that request is in flight.
 */
export const LITERAL_SOURCE = "literal";

/** Headers the preview route uses to say what JSON would have carried. */
export const PREVIEW_SAMPLE_HEADER = "X-Preview-Sample";
export const PREVIEW_SUBSTITUTIONS_HEADER = "X-Preview-Substitutions";

/** The download route's own header, so a client can check the bytes. */
export const CONTENT_SHA256_HEADER = "X-Content-SHA256";

/**
 * A query must say what was asked. The same floor the API enforces and a
 * `CHECK` constraint enforces behind it.
 */
export const ACK_NOTE_MIN_LENGTH = 10;
export const ACK_REFERENCE_MAX_LENGTH = 64;
