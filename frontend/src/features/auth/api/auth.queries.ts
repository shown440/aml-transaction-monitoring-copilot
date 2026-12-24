/**
 * Credential self-service.
 *
 * Sign-in, refresh and sign-out are not here: the API client owns the
 * access token and performs those itself, and the auth provider wraps
 * them. What is left is the one call a signed-in user makes about their
 * own credential.
 */

import { useMutation, type UseMutationResult } from "@tanstack/react-query";

import { AUTH_ENDPOINTS } from "@/features/auth/constants/api-endpoints";
import { apiClient } from "@/shared/api/client";
import type { User } from "@/shared/types/domain";

export interface ChangePasswordInput {
  readonly currentPassword: string;
  readonly newPassword: string;
}

/**
 * Rotate your own password.
 *
 * ## Success ends the session, on purpose
 *
 * The server moves `password_changed_at` to now and refuses every access
 * token minted before that instant — including the one that made this
 * call. If the reason for changing the password was that somebody else
 * knew it, this is what evicts them; signing the caller out too is the
 * honest consequence, so the screen treats success as "now sign in
 * again" rather than trying to carry on.
 *
 * No query invalidation, for the same reason: there is no session left to
 * refetch anything with.
 *
 * `skipAuthRetry` matters here. A 401 from this endpoint means the
 * *current* password was wrong, and the client's reflex to refresh and
 * replay would turn a clear "that password is incorrect" into a confusing
 * second attempt.
 */
export function useChangePassword(): UseMutationResult<User, Error, ChangePasswordInput> {
  return useMutation({
    mutationFn: ({ currentPassword, newPassword }: ChangePasswordInput) =>
      apiClient.post<User>(
        AUTH_ENDPOINTS.changePassword,
        { current_password: currentPassword, new_password: newPassword },
        { skipAuthRetry: true },
      ),
  });
}
