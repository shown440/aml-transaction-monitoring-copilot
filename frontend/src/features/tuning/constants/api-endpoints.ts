/**
 * Every URL the tuning feature calls, relative to the versioned prefix.
 *
 * Note what is absent: there is no endpoint here that writes a rule. The
 * apply call posts to `/tuning`, and the backend hands the proposal to
 * rule administration — so this screen cannot bypass the pre-activation
 * checks or the maker-checker control even if somebody wanted it to.
 */

const BASE = "/tuning";

export const TUNING_ENDPOINTS = {
  /** Rule performance and what the dispositions support. */
  review: `${BASE}/review`,
  recommendations: `${BASE}/recommendations`,
  apply: (recommendationId: string) => `${BASE}/recommendations/${recommendationId}/apply`,
  dismiss: (recommendationId: string) => `${BASE}/recommendations/${recommendationId}/dismiss`,
} as const;

/**
 * The backend requires a reason of at least ten characters on a
 * dismissal, enforced by a `CHECK` constraint as well as by the service.
 * Stated here so the form marks it required rather than letting the
 * request fail.
 */
export const TUNING_REASON_MIN_LENGTH = 10;
export const TUNING_REASON_MAX_LENGTH = 500;
