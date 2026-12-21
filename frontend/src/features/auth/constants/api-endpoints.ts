/**
 * Session and credential endpoints.
 *
 * Login, refresh and logout are called by the API client and the auth
 * provider directly, because they are what the client's own token
 * handling is built out of; the rest of the feature goes through here.
 */

export const AUTH_ENDPOINTS = {
  changePassword: "/auth/change-password",
  me: "/auth/me",
} as const;
