/**
 * User administration hooks. Every call this feature makes lives here.
 *
 * The key factory is hierarchical, like the alert feature's: invalidating
 * `userKeys.lists()` refreshes every filtered page without discarding a
 * cached detail, and `userKeys.all` clears the feature. Each mutation
 * invalidates both the lists and the one user it touched, because a role
 * change or a deactivation alters the row in the table *and* which
 * actions the detail drawer should offer.
 *
 * There is no delete hook, and that is not an omission. The backend
 * deliberately exposes no delete: dispositions, filings and audit entries
 * name their author, and removing the row would leave those records
 * pointing at nothing — a hole in precisely the trail an examiner
 * follows. Deactivation is the irreversible-looking action the UI offers
 * instead, and it stops every live session on the next request.
 */

import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseMutationResult,
  type UseQueryResult,
} from "@tanstack/react-query";

import { USER_ENDPOINTS } from "@/features/users/constants/api-endpoints";
import { apiClient } from "@/shared/api/client";
import { features } from "@/shared/config/environment";
import type { TemporaryPassword, User, UserPage, UserRole } from "@/shared/types/domain";

// ── Query keys ───────────────────────────────────────────────────────

// `| undefined` is spelled out on each field: under
// `exactOptionalPropertyTypes` an optional property does not implicitly
// accept `undefined`, and these filters are assembled by spreading values
// that are usually absent.
export interface UserFilters {
  readonly role?: UserRole | undefined;
  readonly isActive?: boolean | undefined;
  /** Substring match on name or email, server-side. */
  readonly search?: string | undefined;
  readonly page?: number | undefined;
  readonly pageSize?: number | undefined;
}

export const userKeys = {
  all: ["users"] as const,
  lists: () => [...userKeys.all, "list"] as const,
  list: (filters: UserFilters) => [...userKeys.lists(), filters] as const,
  details: () => [...userKeys.all, "detail"] as const,
  detail: (userId: string) => [...userKeys.details(), userId] as const,
} as const;

// ── Queries ──────────────────────────────────────────────────────────

/**
 * The user directory, filtered and paged server-side.
 *
 * Server-side even though a bank's analyst roster is small: the endpoint
 * caps `limit` at 200, so a client-side filter over "all users" would
 * quietly stop seeing people once the 201st was hired.
 */
export function useUserList(filters: UserFilters = {}): UseQueryResult<UserPage> {
  const pageSize = filters.pageSize ?? features.tablePageSize;
  const page = filters.page ?? 1;

  return useQuery({
    queryKey: userKeys.list({ ...filters, page, pageSize }),
    queryFn: ({ signal }) =>
      apiClient.get<UserPage>(USER_ENDPOINTS.list, {
        // Threaded through so a superseded search aborts its request
        // rather than racing the one that replaced it.
        signal,
        query: {
          role: filters.role,
          is_active: filters.isActive,
          q: filters.search,
          limit: pageSize,
          offset: (page - 1) * pageSize,
        },
      }),
    // Keeps the current page on screen while the next loads, so typing in
    // the search box does not flash a skeleton on every keystroke.
    placeholderData: (previous) => previous,
  });
}

/** One user. Used by the detail drawer, which is opened on demand. */
export function useUserDetail(userId: string | undefined): UseQueryResult<User> {
  return useQuery({
    queryKey: userKeys.detail(userId ?? ""),
    queryFn: ({ signal }) =>
      apiClient.get<User>(USER_ENDPOINTS.detail(userId ?? ""), { signal }),
    enabled: userId !== undefined && userId !== "",
  });
}

// ── Mutations ────────────────────────────────────────────────────────

/** Invalidate the lists plus one user's detail. Every mutation ends here. */
function useUserInvalidator(): (userId?: string) => Promise<void> {
  const queryClient = useQueryClient();

  return async (userId?: string): Promise<void> => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: userKeys.lists() }),
      ...(userId !== undefined
        ? [queryClient.invalidateQueries({ queryKey: userKeys.detail(userId) })]
        : []),
    ]);
  };
}

export interface CreateUserInput {
  readonly email: string;
  readonly fullName: string;
  readonly role: UserRole;
}

/**
 * Create an account and receive its one-time password.
 *
 * The caller never supplies a password: the server generates it, returns
 * it once, stores only the hash, and flags the account
 * `must_change_password`. So the administrator's knowledge of the
 * credential expires the first time its owner signs in — which is what
 * keeps "an admin created this account" from meaning "an admin can act as
 * this user indefinitely".
 */
export function useCreateUser(): UseMutationResult<TemporaryPassword, Error, CreateUserInput> {
  const invalidate = useUserInvalidator();

  return useMutation({
    mutationFn: ({ email, fullName, role }: CreateUserInput) =>
      apiClient.post<TemporaryPassword>(USER_ENDPOINTS.create, {
        email,
        full_name: fullName,
        role,
      }),
    onSuccess: async (data) => {
      await invalidate(data.user.user_id);
    },
  });
}

export interface UpdateUserInput {
  readonly userId: string;
  /** Omitted fields are left alone; the backend treats `null` as absent. */
  readonly fullName?: string | undefined;
  readonly role?: UserRole | undefined;
}

/**
 * Rename a user, change their role, or both.
 *
 * Two refusals come back from the server rather than being pre-empted
 * here: demoting the last active administrator, and an administrator
 * changing their own role. Both end with nobody able to administer the
 * system, and both are checked against the database — a UI that tried to
 * decide it from the current page would be wrong the moment someone else
 * changed a role in another tab.
 */
export function useUpdateUser(): UseMutationResult<User, Error, UpdateUserInput> {
  const invalidate = useUserInvalidator();

  return useMutation({
    mutationFn: ({ userId, fullName, role }: UpdateUserInput) =>
      apiClient.patch<User>(USER_ENDPOINTS.update(userId), {
        ...(fullName !== undefined ? { full_name: fullName } : {}),
        ...(role !== undefined ? { role } : {}),
      }),
    onSuccess: async (data) => {
      await invalidate(data.user_id);
    },
  });
}

/** Revoke access, keeping the account and its history. */
export function useDeactivateUser(): UseMutationResult<User, Error, string> {
  const invalidate = useUserInvalidator();

  return useMutation({
    mutationFn: (userId: string) => apiClient.post<User>(USER_ENDPOINTS.deactivate(userId)),
    onSuccess: async (data) => {
      await invalidate(data.user_id);
    },
  });
}

/** Restore access. The password is untouched — see the endpoint's note. */
export function useReactivateUser(): UseMutationResult<User, Error, string> {
  const invalidate = useUserInvalidator();

  return useMutation({
    mutationFn: (userId: string) => apiClient.post<User>(USER_ENDPOINTS.reactivate(userId)),
    onSuccess: async (data) => {
      await invalidate(data.user_id);
    },
  });
}

/**
 * Issue a fresh one-time password.
 *
 * Every existing session for that user stops working, and the account can
 * do nothing but change its password until the owner sets one. This is
 * the forgotten-password path in a stack with no mail server, so the
 * administrator passes the result on over a channel they trust.
 */
export function useResetUserPassword(): UseMutationResult<TemporaryPassword, Error, string> {
  const invalidate = useUserInvalidator();

  return useMutation({
    mutationFn: (userId: string) =>
      apiClient.post<TemporaryPassword>(USER_ENDPOINTS.resetPassword(userId)),
    onSuccess: async (data) => {
      await invalidate(data.user.user_id);
    },
  });
}

/**
 * Clear a failed-login lockout without touching the password.
 *
 * For a user who still knows their password. Resetting instead would
 * force a pointless rotation and erase the signal that somebody was
 * guessing at the account.
 */
export function useUnlockUser(): UseMutationResult<User, Error, string> {
  const invalidate = useUserInvalidator();

  return useMutation({
    mutationFn: (userId: string) => apiClient.post<User>(USER_ENDPOINTS.unlock(userId)),
    onSuccess: async (data) => {
      await invalidate(data.user_id);
    },
  });
}
