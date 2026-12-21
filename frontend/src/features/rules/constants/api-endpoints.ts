/**
 * Every URL this feature calls, relative to the versioned API prefix.
 *
 * Two surfaces live under `/rules`, and the split is deliberate. The bare
 * path is the read-only catalogue every analyst may see — it reports the
 * thresholds the engine is enforcing right now. Everything else here
 * changes them and is restricted to an administrator, with a second
 * person required before detection can be reduced.
 */

const BASE = "/rules";

export const RULE_ENDPOINTS = {
  /** Catalogue: resolved from the running engine, open to any analyst. */
  catalogue: BASE,
  definitions: `${BASE}/definitions`,
  templates: `${BASE}/templates`,
  create: BASE,
  update: (ruleId: string) => `${BASE}/${ruleId}`,
  setEnabled: (ruleId: string) => `${BASE}/${ruleId}/enabled`,
  versions: (ruleId: string) => `${BASE}/${ruleId}/versions`,
  backtest: `${BASE}/backtest`,
  changeRequests: `${BASE}/change-requests`,
  approve: (requestId: string) => `${BASE}/change-requests/${requestId}/approve`,
  reject: (requestId: string) => `${BASE}/change-requests/${requestId}/reject`,
} as const;

/**
 * The backend requires a reason on every change and stores it on the
 * audit entry. Enforced here too so the field is marked required in the
 * form rather than refused after submission.
 */
export const RULE_REASON_MIN_LENGTH = 8;
export const RULE_REASON_MAX_LENGTH = 500;

/** `GET /rules/change-requests` caps `limit` at 200. */
export const CHANGE_REQUEST_PAGE_SIZE_MAX = 200;
