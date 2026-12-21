/**
 * Watchlist hooks. Every call this feature makes lives here.
 *
 * The key factory is hierarchical, like the rule feature's: invalidating
 * `watchlistKeys.lists()` refreshes the list table without discarding a
 * cached version history or a name test somebody is still reading.
 *
 * Two deliberate absences. There is no delete hook, because the backend
 * exposes no delete for a list that has ever screened: alerts name the
 * list and the version that raised them, and removing those rows would
 * leave a filing citing nothing. Switching the list off is the
 * irreversible-looking action offered instead, and it needs a compliance
 * officer and a stated reason.
 *
 * And no upload reports success as though it had taken effect. An upload
 * produces a *pending* version that screens nothing; what the response
 * carries is the diff somebody has to approve. The caller must show that
 * rather than report "uploaded".
 */

import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseMutationResult,
  type UseQueryResult,
} from "@tanstack/react-query";

import { WATCHLIST_ENDPOINTS } from "@/features/watchlists/constants/api-endpoints";
import { apiClient } from "@/shared/api/client";
import { features } from "@/shared/config/environment";
import type {
  NameTestResult,
  Watchlist,
  WatchlistEntryPage,
  WatchlistExemption,
  WatchlistExemptionPage,
  WatchlistPage,
  WatchlistSource,
  WatchlistUploadResult,
  WatchlistVersion,
  WatchlistVersionPage,
} from "@/shared/types/domain";

// ── Query keys ───────────────────────────────────────────────────────

export const watchlistKeys = {
  all: ["watchlists"] as const,
  lists: () => [...watchlistKeys.all, "list"] as const,
  list: (enabledOnly: boolean) => [...watchlistKeys.lists(), enabledOnly] as const,
  versions: (code: string) => [...watchlistKeys.all, "versions", code] as const,
  entries: (versionId: string, page: number, search: string) =>
    [...watchlistKeys.all, "entries", versionId, page, search] as const,
  exemptions: () => [...watchlistKeys.all, "exemptions"] as const,
  exemptionList: (customerId: string, activeOnly: boolean) =>
    [...watchlistKeys.exemptions(), customerId, activeOnly] as const,
} as const;

// ── Queries ──────────────────────────────────────────────────────────

/** Every list the institution screens against, enabled or not. */
export function useWatchlists(enabledOnly = false): UseQueryResult<WatchlistPage> {
  return useQuery({
    queryKey: watchlistKeys.list(enabledOnly),
    queryFn: ({ signal }) =>
      apiClient.get<WatchlistPage>(WATCHLIST_ENDPOINTS.lists, {
        signal,
        query: { enabled_only: enabledOnly },
      }),
  });
}

/** Every version uploaded for one list, newest first. Opened on demand. */
export function useWatchlistVersions(
  code: string | undefined,
): UseQueryResult<WatchlistVersionPage> {
  return useQuery({
    queryKey: watchlistKeys.versions(code ?? ""),
    queryFn: ({ signal }) =>
      apiClient.get<WatchlistVersionPage>(WATCHLIST_ENDPOINTS.versions(code ?? ""), { signal }),
    enabled: code !== undefined && code !== "",
  });
}

export interface EntryFilters {
  readonly page?: number | undefined;
  readonly pageSize?: number | undefined;
  readonly search?: string | undefined;
}

/** One version's names, paged and searchable. */
export function useWatchlistEntries(
  versionId: string | undefined,
  filters: EntryFilters = {},
): UseQueryResult<WatchlistEntryPage> {
  const pageSize = filters.pageSize ?? features.tablePageSize;
  const page = filters.page ?? 1;
  const search = filters.search ?? "";

  return useQuery({
    queryKey: watchlistKeys.entries(versionId ?? "", page, search),
    queryFn: ({ signal }) =>
      apiClient.get<WatchlistEntryPage>(WATCHLIST_ENDPOINTS.entries(versionId ?? ""), {
        signal,
        query: {
          limit: pageSize,
          offset: (page - 1) * pageSize,
          search: search === "" ? undefined : search,
        },
      }),
    enabled: versionId !== undefined && versionId !== "",
    placeholderData: (previous) => previous,
  });
}

export interface ExemptionFilters {
  readonly customerId?: string | undefined;
  readonly activeOnly?: boolean | undefined;
}

/** Discounted matches, requested and approved. */
export function useExemptions(
  filters: ExemptionFilters = {},
): UseQueryResult<WatchlistExemptionPage> {
  const customerId = filters.customerId ?? "";
  const activeOnly = filters.activeOnly ?? false;

  return useQuery({
    queryKey: watchlistKeys.exemptionList(customerId, activeOnly),
    queryFn: ({ signal }) =>
      apiClient.get<WatchlistExemptionPage>(WATCHLIST_ENDPOINTS.exemptions, {
        signal,
        query: {
          customer_id: customerId === "" ? undefined : customerId,
          active_only: activeOnly,
        },
      }),
  });
}

// ── Mutations ────────────────────────────────────────────────────────

/**
 * Invalidate everything a watchlist change can touch.
 *
 * Broad on purpose: activating a version closes another, changes the
 * list's current version, and alters what every screen test would return.
 * Invalidating precisely would mean enumerating those effects at each
 * call site, and missing one leaves a screen reporting a list that is no
 * longer in force.
 */
function useWatchlistInvalidator(): (code?: string) => Promise<void> {
  const queryClient = useQueryClient();

  return async (code?: string): Promise<void> => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: watchlistKeys.lists() }),
      queryClient.invalidateQueries({ queryKey: watchlistKeys.exemptions() }),
      ...(code !== undefined
        ? [queryClient.invalidateQueries({ queryKey: watchlistKeys.versions(code) })]
        : []),
    ]);
  };
}

export interface CreateWatchlistInput {
  readonly code: string;
  readonly name: string;
  readonly source: WatchlistSource;
  readonly description: string;
}

/**
 * Register a list. It screens nothing until a version is activated.
 *
 * Created enabled with `current_version` 0, which is the honest state:
 * the institution intends to screen against this list and has not yet
 * been given its names.
 */
export function useCreateWatchlist(): UseMutationResult<
  { readonly watchlist: Watchlist },
  Error,
  CreateWatchlistInput
> {
  const invalidate = useWatchlistInvalidator();

  return useMutation({
    mutationFn: (input: CreateWatchlistInput) =>
      apiClient.post<{ readonly watchlist: Watchlist }>(WATCHLIST_ENDPOINTS.create, {
        code: input.code,
        name: input.name,
        source: input.source,
        description: input.description,
      }),
    onSuccess: async (data) => {
      await invalidate(data.watchlist.code);
    },
  });
}

export interface UploadVersionInput {
  readonly code: string;
  readonly file: File;
  readonly notes: string;
}

/**
 * Upload a file as a pending version.
 *
 * Nothing screens as a result. The response is the diff an approver
 * reads, and the removal count is the number they are being asked about —
 * a publisher's truncated feed and a legitimate de-listing look identical
 * in the file itself.
 */
export function useUploadVersion(): UseMutationResult<
  WatchlistUploadResult,
  Error,
  UploadVersionInput
> {
  const invalidate = useWatchlistInvalidator();

  return useMutation({
    mutationFn: (input: UploadVersionInput) => {
      const form = new FormData();
      form.append("file", input.file);
      form.append("notes", input.notes);
      return apiClient.upload<WatchlistUploadResult>(WATCHLIST_ENDPOINTS.upload(input.code), form);
    },
    onSuccess: async (_data, input) => {
      await invalidate(input.code);
    },
  });
}

export interface VersionDecisionInput {
  readonly versionId: string;
  readonly code: string;
  readonly reason: string;
}

/** Put a pending version into force. Refused for the person who uploaded it. */
export function useActivateVersion(): UseMutationResult<
  { readonly version: WatchlistVersion },
  Error,
  VersionDecisionInput
> {
  const invalidate = useWatchlistInvalidator();

  return useMutation({
    mutationFn: (input: VersionDecisionInput) =>
      apiClient.post<{ readonly version: WatchlistVersion }>(
        WATCHLIST_ENDPOINTS.activate(input.versionId),
        { reason: input.reason },
      ),
    onSuccess: async (_data, input) => {
      await invalidate(input.code);
    },
  });
}

/** Refuse a pending version. Its names are discarded; the record stays. */
export function useRejectVersion(): UseMutationResult<
  { readonly version: WatchlistVersion },
  Error,
  VersionDecisionInput
> {
  const invalidate = useWatchlistInvalidator();

  return useMutation({
    mutationFn: (input: VersionDecisionInput) =>
      apiClient.post<{ readonly version: WatchlistVersion }>(
        WATCHLIST_ENDPOINTS.reject(input.versionId),
        { reason: input.reason },
      ),
    onSuccess: async (_data, input) => {
      await invalidate(input.code);
    },
  });
}

export interface SetWatchlistEnabledInput {
  readonly code: string;
  readonly enabled: boolean;
  readonly reason: string;
}

/**
 * Switch a whole list in or out of screening.
 *
 * Needs a compliance officer in both directions. Switching one *on* also
 * starts raising alerts against names nobody at the bank has reviewed,
 * and the reason recorded here is what explains next week's step change
 * in the alert count.
 */
export function useSetWatchlistEnabled(): UseMutationResult<
  { readonly watchlist: Watchlist },
  Error,
  SetWatchlistEnabledInput
> {
  const invalidate = useWatchlistInvalidator();

  return useMutation({
    mutationFn: (input: SetWatchlistEnabledInput) =>
      apiClient.patch<{ readonly watchlist: Watchlist }>(
        WATCHLIST_ENDPOINTS.setEnabled(input.code),
        { enabled: input.enabled, reason: input.reason },
      ),
    onSuccess: async (_data, input) => {
      await invalidate(input.code);
    },
  });
}

export interface NameTestInput {
  readonly name: string;
  /** Defaults to the rule's own threshold, so the screen matches the engine. */
  readonly threshold?: string | undefined;
}

/**
 * Score a name against the live lists.
 *
 * A mutation rather than a query even though it changes nothing: the
 * input is typed by a person, the result is read once, and caching a
 * customer's name against a query key would keep it in memory long after
 * the screen was closed.
 */
export function useScreenName(): UseMutationResult<NameTestResult, Error, NameTestInput> {
  return useMutation({
    mutationFn: (input: NameTestInput) =>
      apiClient.post<NameTestResult>(WATCHLIST_ENDPOINTS.screen, {
        name: input.name,
        ...(input.threshold !== undefined ? { threshold: input.threshold } : {}),
      }),
  });
}

export interface RequestExemptionInput {
  readonly customerId: string;
  readonly watchlistCode: string;
  readonly entryExternalId: string;
  readonly listedName: string;
  readonly reason: string;
}

/**
 * Ask for one customer to be discounted against one listed name.
 *
 * Created inactive: until somebody approves it the match keeps alerting,
 * which is the correct behaviour for a decision that has been argued but
 * not accepted.
 */
export function useRequestExemption(): UseMutationResult<
  { readonly exemption: WatchlistExemption },
  Error,
  RequestExemptionInput
> {
  const invalidate = useWatchlistInvalidator();

  return useMutation({
    mutationFn: (input: RequestExemptionInput) =>
      apiClient.post<{ readonly exemption: WatchlistExemption }>(WATCHLIST_ENDPOINTS.exemptions, {
        customer_id: input.customerId,
        watchlist_code: input.watchlistCode,
        entry_external_id: input.entryExternalId,
        listed_name: input.listedName,
        reason: input.reason,
      }),
    onSuccess: async () => {
      await invalidate();
    },
  });
}

/** Accept a discounted match. The server defaults the expiry. */
export function useApproveExemption(): UseMutationResult<
  { readonly exemption: WatchlistExemption },
  Error,
  { readonly exemptionId: string }
> {
  const invalidate = useWatchlistInvalidator();

  return useMutation({
    mutationFn: (input: { readonly exemptionId: string }) =>
      apiClient.post<{ readonly exemption: WatchlistExemption }>(
        WATCHLIST_ENDPOINTS.approveExemption(input.exemptionId),
        {},
      ),
    onSuccess: async () => {
      await invalidate();
    },
  });
}

/** Put a customer back in scope. Takes effect at once. */
export function useRevokeExemption(): UseMutationResult<
  { readonly exemption: WatchlistExemption },
  Error,
  { readonly exemptionId: string; readonly reason: string }
> {
  const invalidate = useWatchlistInvalidator();

  return useMutation({
    mutationFn: (input: { readonly exemptionId: string; readonly reason: string }) =>
      apiClient.post<{ readonly exemption: WatchlistExemption }>(
        WATCHLIST_ENDPOINTS.revokeExemption(input.exemptionId),
        { reason: input.reason },
      ),
    onSuccess: async () => {
      await invalidate();
    },
  });
}
