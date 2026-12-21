/**
 * Rule administration hooks. Every call this feature makes lives here.
 *
 * The key factory is hierarchical, like the user and alert features':
 * invalidating `ruleKeys.lists()` refreshes the definition table without
 * discarding a cached version history.
 *
 * Two things are deliberately *not* here. There is no delete hook,
 * because the backend exposes no delete — alerts, dispositions and audit
 * entries name the rule that produced them, and removing the definition
 * would leave those records pointing at nothing. Disabling is the
 * irreversible-looking action offered instead, and it needs a second
 * person's approval.
 *
 * And no mutation reports success on its own: every write returns whether
 * it was *applied* or *staged*, and the caller must read that rather than
 * assume. A tightening takes effect at once; a loosening waits.
 */

import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseMutationResult,
  type UseQueryResult,
} from "@tanstack/react-query";

import { RULE_ENDPOINTS } from "@/features/rules/constants/api-endpoints";
import { apiClient } from "@/shared/api/client";
import { features } from "@/shared/config/environment";
import type {
  ChangeRequestStatus,
  CheckReport,
  RuleChangeRequest,
  RuleChangeRequestPage,
  RuleCreateResult,
  RuleDefinitionPage,
  RuleTemplatePage,
  RuleVersionPage,
  RuleWriteResult,
} from "@/shared/types/domain";

// ── Query keys ───────────────────────────────────────────────────────

export type RuleScope = "all" | "enabled" | "disabled";

export const ruleKeys = {
  all: ["rules"] as const,
  lists: () => [...ruleKeys.all, "list"] as const,
  list: (scope: RuleScope) => [...ruleKeys.lists(), scope] as const,
  templates: () => [...ruleKeys.all, "templates"] as const,
  versions: (ruleId: string) => [...ruleKeys.all, "versions", ruleId] as const,
  changeRequests: () => [...ruleKeys.all, "change-requests"] as const,
  changeRequestList: (status: ChangeRequestStatus | "all", page: number) =>
    [...ruleKeys.changeRequests(), status, page] as const,
} as const;

// ── Queries ──────────────────────────────────────────────────────────

/** The stored definitions, enabled and disabled. */
export function useRuleDefinitions(scope: RuleScope = "all"): UseQueryResult<RuleDefinitionPage> {
  return useQuery({
    queryKey: ruleKeys.list(scope),
    queryFn: ({ signal }) =>
      apiClient.get<RuleDefinitionPage>(RULE_ENDPOINTS.definitions, {
        signal,
        query: { scope },
      }),
  });
}

/**
 * The templates a rule may be built from.
 *
 * Rarely changes — it is the set of rule classes in the deployed build —
 * so it is cached for the session rather than refetched per visit.
 */
export function useRuleTemplates(): UseQueryResult<RuleTemplatePage> {
  return useQuery({
    queryKey: ruleKeys.templates(),
    queryFn: ({ signal }) => apiClient.get<RuleTemplatePage>(RULE_ENDPOINTS.templates, { signal }),
    staleTime: Number.POSITIVE_INFINITY,
  });
}

/** Every state one rule has been in, newest first. Opened on demand. */
export function useRuleVersions(ruleId: string | undefined): UseQueryResult<RuleVersionPage> {
  return useQuery({
    queryKey: ruleKeys.versions(ruleId ?? ""),
    queryFn: ({ signal }) =>
      apiClient.get<RuleVersionPage>(RULE_ENDPOINTS.versions(ruleId ?? ""), { signal }),
    enabled: ruleId !== undefined && ruleId !== "",
  });
}

export interface ChangeRequestFilters {
  readonly status?: ChangeRequestStatus | undefined;
  readonly page?: number | undefined;
  readonly pageSize?: number | undefined;
}

/** The maker-checker queue. */
export function useChangeRequests(
  filters: ChangeRequestFilters = {},
): UseQueryResult<RuleChangeRequestPage> {
  const pageSize = filters.pageSize ?? features.tablePageSize;
  const page = filters.page ?? 1;

  return useQuery({
    queryKey: ruleKeys.changeRequestList(filters.status ?? "all", page),
    queryFn: ({ signal }) =>
      apiClient.get<RuleChangeRequestPage>(RULE_ENDPOINTS.changeRequests, {
        signal,
        query: {
          status: filters.status,
          limit: pageSize,
          offset: (page - 1) * pageSize,
        },
      }),
    placeholderData: (previous) => previous,
  });
}

// ── Mutations ────────────────────────────────────────────────────────

/**
 * Invalidate everything a rule change can touch.
 *
 * Broad on purpose: a single approval can alter a definition, close a
 * version, open another, and empty a queue entry. Invalidating precisely
 * would mean enumerating those four effects at every call site, and
 * missing one leaves a screen showing a rule that is no longer in force.
 */
function useRuleInvalidator(): (ruleId?: string) => Promise<void> {
  const queryClient = useQueryClient();

  return async (ruleId?: string): Promise<void> => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ruleKeys.lists() }),
      queryClient.invalidateQueries({ queryKey: ruleKeys.changeRequests() }),
      // The read-only catalogue reports the thresholds in force, so it is
      // stale the moment any of this succeeds.
      queryClient.invalidateQueries({ queryKey: ["meta", "rules"] }),
      ...(ruleId !== undefined
        ? [queryClient.invalidateQueries({ queryKey: ruleKeys.versions(ruleId) })]
        : []),
    ]);
  };
}

/** Values as the API takes them: money and ratios as exact strings. */
export type RuleParameterValues = Readonly<Record<string, string | number>>;

export interface CreateRuleInput {
  readonly templateId: string;
  readonly ruleName: string;
  readonly description: string;
  readonly regulationRef: string;
  readonly parameters: RuleParameterValues;
  readonly reason: string;
}

/**
 * Create a rule from a template.
 *
 * Takes effect immediately when its generated checks pass: a new rule can
 * only add alerts, and every alert it adds lands in a queue a human
 * reads. Requiring a second signature to *increase* vigilance would teach
 * the team to route around the control.
 */
export function useCreateRule(): UseMutationResult<RuleCreateResult, Error, CreateRuleInput> {
  const invalidate = useRuleInvalidator();

  return useMutation({
    mutationFn: (input: CreateRuleInput) =>
      apiClient.post<RuleCreateResult>(RULE_ENDPOINTS.create, {
        template_id: input.templateId,
        rule_name: input.ruleName,
        description: input.description,
        regulation_ref: input.regulationRef,
        parameters: input.parameters,
        reason: input.reason,
      }),
    onSuccess: async (data) => {
      await invalidate(data.definition.rule_id);
    },
  });
}

export interface UpdateRuleInput {
  readonly ruleId: string;
  readonly parameters?: RuleParameterValues | undefined;
  readonly ruleName?: string | undefined;
  readonly description?: string | undefined;
  readonly regulationRef?: string | undefined;
  readonly reason: string;
}

/**
 * Retune a rule.
 *
 * Whether this applies or stages is the server's decision, taken from the
 * declared direction of each parameter — it is not inferred here. The
 * result says which happened and the caller must surface it.
 */
export function useUpdateRule(): UseMutationResult<RuleWriteResult, Error, UpdateRuleInput> {
  const invalidate = useRuleInvalidator();

  return useMutation({
    mutationFn: (input: UpdateRuleInput) =>
      apiClient.patch<RuleWriteResult>(RULE_ENDPOINTS.update(input.ruleId), {
        ...(input.parameters !== undefined ? { parameters: input.parameters } : {}),
        ...(input.ruleName !== undefined ? { rule_name: input.ruleName } : {}),
        ...(input.description !== undefined ? { description: input.description } : {}),
        ...(input.regulationRef !== undefined ? { regulation_ref: input.regulationRef } : {}),
        reason: input.reason,
      }),
    onSuccess: async (_data, input) => {
      await invalidate(input.ruleId);
    },
  });
}

export interface SetRuleEnabledInput {
  readonly ruleId: string;
  readonly enabled: boolean;
  readonly reason: string;
}

/**
 * Switch a rule on, or ask for permission to switch it off.
 *
 * Disabling is the one administrative act that can stop filings being
 * raised while leaving nothing in any queue to reveal it, so it is staged
 * for approval. Enabling applies at once.
 */
export function useSetRuleEnabled(): UseMutationResult<RuleWriteResult, Error, SetRuleEnabledInput> {
  const invalidate = useRuleInvalidator();

  return useMutation({
    mutationFn: (input: SetRuleEnabledInput) =>
      apiClient.post<RuleWriteResult>(RULE_ENDPOINTS.setEnabled(input.ruleId), {
        enabled: input.enabled,
        reason: input.reason,
      }),
    onSuccess: async (_data, input) => {
      await invalidate(input.ruleId);
    },
  });
}

export interface BacktestInput {
  readonly templateId: string;
  readonly parameters: RuleParameterValues;
}

/**
 * Preview what a parameter set would do, storing nothing.
 *
 * Runs the same checks and the same backtest as the blocking gate, so the
 * figure an administrator reads here cannot disagree with the decision
 * that follows it.
 */
export function useBacktestRule(): UseMutationResult<CheckReport, Error, BacktestInput> {
  return useMutation({
    mutationFn: (input: BacktestInput) =>
      apiClient.post<CheckReport>(RULE_ENDPOINTS.backtest, {
        template_id: input.templateId,
        parameters: input.parameters,
      }),
  });
}

export interface DecisionInput {
  readonly requestId: string;
  readonly reason: string;
}

/** Approve a staged change. Refused for the person who requested it. */
export function useApproveChange(): UseMutationResult<RuleWriteResult, Error, DecisionInput> {
  const invalidate = useRuleInvalidator();

  return useMutation({
    mutationFn: (input: DecisionInput) =>
      apiClient.post<RuleWriteResult>(RULE_ENDPOINTS.approve(input.requestId), {
        reason: input.reason,
      }),
    onSuccess: async (data) => {
      await invalidate(data.definition?.rule_id);
    },
  });
}

/** Reject a staged change, with the reason recorded against it. */
export function useRejectChange(): UseMutationResult<
  { readonly change_request: RuleChangeRequest },
  Error,
  DecisionInput
> {
  const invalidate = useRuleInvalidator();

  return useMutation({
    mutationFn: (input: DecisionInput) =>
      apiClient.post<{ readonly change_request: RuleChangeRequest }>(
        RULE_ENDPOINTS.reject(input.requestId),
        { reason: input.reason },
      ),
    onSuccess: async (data) => {
      await invalidate(data.change_request.rule_id);
    },
  });
}
