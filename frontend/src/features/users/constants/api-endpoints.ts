/**
 * Every URL this feature calls, relative to the versioned API prefix.
 *
 * Collected here so a backend route rename is one edit rather than a
 * grep, and so the set of endpoints a feature touches is readable without
 * opening the query module.
 */

const BASE = "/admin/users";

export const USER_ENDPOINTS = {
  list: BASE,
  create: BASE,
  detail: (userId: string) => `${BASE}/${userId}`,
  update: (userId: string) => `${BASE}/${userId}`,
  deactivate: (userId: string) => `${BASE}/${userId}/deactivate`,
  reactivate: (userId: string) => `${BASE}/${userId}/reactivate`,
  resetPassword: (userId: string) => `${BASE}/${userId}/reset-password`,
  unlock: (userId: string) => `${BASE}/${userId}/unlock`,
} as const;

/** The backend caps `limit` at 200 (`MAX_PAGE_SIZE`). Sending more is a 422. */
export const USER_PAGE_SIZE_MAX = 200;
