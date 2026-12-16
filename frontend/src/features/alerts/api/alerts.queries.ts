/**
 * Alert queue and case-management hooks.
 *
 * Every API call in this feature lives here. Components receive data and
 * mutation handles, never a `fetch` — which keeps the query keys in one
 * place and makes cache invalidation reviewable.
 *
 * The key factory is hierarchical on purpose: invalidating
 * `alertKeys.lists()` refreshes every filtered queue without touching a
 * cached case file, and invalidating `alertKeys.all` clears the feature.
 */

import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseMutationResult,
  type UseQueryResult,
} from "@tanstack/react-query";

import { apiClient } from "@/shared/api/client";
import { features } from "@/shared/config/environment";
import type {
  AlertDetail,
  AlertStatus,
  AlertSummary,
  DashboardStats,
  DispositionOutcome,
  Narrative,
  Paged,
  ReplayVerification,
  RiskLevel,
  Transaction,
} from "@/shared/types/domain";

// ── Query keys ───────────────────────────────────────────────────────

// `| undefined` is explicit on every field. Under
// `exactOptionalPropertyTypes` an optional property does not implicitly
// accept `undefined`, and these filters are built by spreading values
// that are frequently absent.
export interface AlertFilters {
  readonly status?: readonly AlertStatus[] | undefined;
  readonly riskLevel?: readonly RiskLevel[] | undefined;
  readonly ruleId?: string | undefined;
  readonly accountNo?: string | undefined;
  readonly assignedToMe?: boolean | undefined;
  readonly requiresCtr?: boolean | undefined;
  readonly requiresStr?: boolean | undefined;
  readonly page?: number | undefined;
  readonly pageSize?: number | undefined;
}

export const alertKeys = {
  all: ["alerts"] as const,
  lists: () => [...alertKeys.all, "list"] as const,
  list: (filters: AlertFilters) => [...alertKeys.lists(), filters] as const,
  details: () => [...alertKeys.all, "detail"] as const,
  detail: (alertId: string) => [...alertKeys.details(), alertId] as const,
  transactions: (alertId: string) => [...alertKeys.detail(alertId), "transactions"] as const,
  stats: () => [...alertKeys.all, "stats"] as const,
  verification: (alertId: string) => [...alertKeys.detail(alertId), "verify"] as const,
} as const;

// ── Queries ──────────────────────────────────────────────────────────

/**
 * The analyst queue, paged server-side.
 *
 * An AML queue reaches tens of thousands of open cases, so filtering and
 * paging are the server's job — fetching it all to filter in the browser
 * is how a dashboard becomes unusable in its second month.
 */
export function useAlertQueue(filters: AlertFilters = {}): UseQueryResult<Paged<AlertSummary>> {
  const pageSize = filters.pageSize ?? features.tablePageSize;
  const page = filters.page ?? 1;

  return useQuery({
    queryKey: alertKeys.list({ ...filters, page, pageSize }),
    queryFn: ({ signal }) =>
      apiClient.get<Paged<AlertSummary>>("/alerts", {
        // `signal` is threaded through so a superseded query aborts its
        // request instead of racing the new one.
        signal,
        query: {
          status: filters.status,
          risk_level: filters.riskLevel,
          rule_id: filters.ruleId,
          account_no: filters.accountNo,
          assigned_to_me: filters.assignedToMe,
          requires_ctr: filters.requiresCtr,
          requires_str: filters.requiresStr,
          limit: pageSize,
          offset: (page - 1) * pageSize,
        },
      }),
    // Keeps the previous page visible while the next loads, so paging
    // does not flash a skeleton over the table.
    placeholderData: (previous) => previous,
  });
}

/** Full case file: rule hits with evidence, narratives, disposition history. */
export function useAlertDetail(alertId: string | undefined): UseQueryResult<AlertDetail> {
  return useQuery({
    queryKey: alertKeys.detail(alertId ?? ""),
    queryFn: ({ signal }) => apiClient.get<AlertDetail>(`/alerts/${alertId ?? ""}`, { signal }),
    enabled: alertId !== undefined && alertId !== "",
  });
}

/** Transactions an alert was raised on. Loaded on demand, not with the case. */
export function useAlertTransactions(
  alertId: string | undefined,
  enabled = true,
): UseQueryResult<{ items: readonly Transaction[]; count: number }> {
  return useQuery({
    queryKey: alertKeys.transactions(alertId ?? ""),
    queryFn: ({ signal }) =>
      apiClient.get<{ items: readonly Transaction[]; count: number }>(
        `/alerts/${alertId ?? ""}/transactions`,
        { signal },
      ),
    enabled: enabled && alertId !== undefined && alertId !== "",
  });
}

export function useDashboardStats(): UseQueryResult<DashboardStats> {
  return useQuery({
    queryKey: alertKeys.stats(),
    queryFn: ({ signal }) => apiClient.get<DashboardStats>("/alerts/stats", { signal }),
  });
}

// ── Mutations ────────────────────────────────────────────────────────

interface StatusChangeInput {
  readonly alertId: string;
  readonly nextStatus: AlertStatus;
  readonly note?: string;
}

/**
 * Move a case along the workflow.
 *
 * Invalidates both the lists and this case's detail: a status change
 * alters the queue the case appears in *and* which actions are now
 * available on it.
 */
export function useChangeAlertStatus(): UseMutationResult<
  { alert_id: string; status: AlertStatus; allowed_transitions: readonly AlertStatus[] },
  Error,
  StatusChangeInput
> {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ alertId, nextStatus, note }: StatusChangeInput) =>
      apiClient.patch<{
        alert_id: string;
        status: AlertStatus;
        allowed_transitions: readonly AlertStatus[];
      }>(`/alerts/${alertId}/status`, { next_status: nextStatus, note: note ?? "" }),

    onSuccess: async (_data, variables) => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: alertKeys.lists() }),
        queryClient.invalidateQueries({ queryKey: alertKeys.detail(variables.alertId) }),
        queryClient.invalidateQueries({ queryKey: alertKeys.stats() }),
      ]);
    },
  });
}

interface DispositionInput {
  readonly alertId: string;
  readonly outcome: DispositionOutcome;
  readonly rationale: string;
  readonly nextStatus: AlertStatus;
}

/**
 * Record a conclusion and move the case, atomically on the server.
 *
 * A disposition without the status change, or a status change with no
 * recorded reasoning, are both audit findings — so the backend commits
 * them together and the UI treats it as one action.
 */
export function useRecordDisposition(): UseMutationResult<
  { alert_id: string; outcome: string; status: AlertStatus },
  Error,
  DispositionInput
> {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ alertId, outcome, rationale, nextStatus }: DispositionInput) =>
      apiClient.post<{ alert_id: string; outcome: string; status: AlertStatus }>(
        `/alerts/${alertId}/disposition`,
        { outcome, rationale, next_status: nextStatus },
      ),

    onSuccess: async (_data, variables) => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: alertKeys.lists() }),
        queryClient.invalidateQueries({ queryKey: alertKeys.detail(variables.alertId) }),
        queryClient.invalidateQueries({ queryKey: alertKeys.stats() }),
      ]);
    },
  });
}

/** Take or reassign a case. */
export function useAssignAlert(): UseMutationResult<
  { alert_id: string; assigned_to: string | null },
  Error,
  { alertId: string; userId?: string }
> {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ alertId, userId }: { alertId: string; userId?: string }) =>
      apiClient.post<{ alert_id: string; assigned_to: string | null }>(
        `/alerts/${alertId}/assign`,
        undefined,
        { query: { user_id: userId } },
      ),
    onSuccess: async (_data, variables) => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: alertKeys.lists() }),
        queryClient.invalidateQueries({ queryKey: alertKeys.detail(variables.alertId) }),
      ]);
    },
  });
}

/**
 * Draft or redraft the STR narrative.
 *
 * This never rejects on a model problem: an unreachable provider, an
 * unparseable reply or a guardrail rejection all return a narrative whose
 * `status` says which, and the UI labels it. So there is no error branch
 * for "the model misbehaved" — only for the request itself failing.
 */
export function useGenerateNarrative(): UseMutationResult<
  Narrative,
  Error,
  { alertId: string; force?: boolean }
> {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ alertId, force }: { alertId: string; force?: boolean }) =>
      apiClient.post<Narrative>(`/alerts/${alertId}/narrative`, undefined, {
        query: { force: force ?? false },
      }),
    onSuccess: async (_data, variables) => {
      await queryClient.invalidateQueries({ queryKey: alertKeys.detail(variables.alertId) });
    },
  });
}

/**
 * Re-run a stored alert and confirm the verdict reproduces.
 *
 * A mutation rather than a query because it is an explicit action the
 * analyst takes, and should not run on mount or refetch on focus.
 */
export function useVerifyReplay(): UseMutationResult<ReplayVerification, Error, string> {
  return useMutation({
    mutationFn: (alertId: string) =>
      apiClient.post<ReplayVerification>(`/screening/verify/${alertId}`),
  });
}
