/**
 * Threshold-tuning hooks. Every call this feature makes lives here.
 *
 * Two deliberate properties.
 *
 * **Applying invalidates the rule feature's caches too.** A proposal that
 * takes effect changes a definition; one that is staged adds a row to the
 * approvals queue. Either way the rules screen is stale the moment this
 * succeeds, and leaving it cached would show a threshold that is no
 * longer the one in force.
 *
 * **No mutation reports success on its own.** `useApplyRecommendation`
 * resolves with `staged_for_approval`, and the caller must read it. An
 * administrator told "applied" when the change is in fact waiting for a
 * second signature will quote a threshold the engine is not enforcing.
 */

import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseMutationResult,
  type UseQueryResult,
} from "@tanstack/react-query";

import { ruleKeys } from "@/features/rules/api/rules.queries";
import { TUNING_ENDPOINTS } from "@/features/tuning/constants/api-endpoints";
import { apiClient } from "@/shared/api/client";
import type {
  RecommendationStatus,
  TuningApplyResult,
  TuningGenerateResult,
  TuningRecommendation,
  TuningRecommendationPage,
  TuningReviewPage,
} from "@/shared/types/domain";

// ── Query keys ───────────────────────────────────────────────────────

export const tuningKeys = {
  all: ["tuning"] as const,
  review: () => [...tuningKeys.all, "review"] as const,
  recommendations: () => [...tuningKeys.all, "recommendations"] as const,
  recommendationList: (status: RecommendationStatus | "all") =>
    [...tuningKeys.recommendations(), status] as const,
} as const;

// ── Queries ──────────────────────────────────────────────────────────

/**
 * Rule performance and the proposals it supports.
 *
 * Not cached aggressively: it is computed from dispositions that analysts
 * are recording while this screen is open, and a stale precision figure
 * is the one number on the page nobody should be looking at.
 */
export function useTuningReview(): UseQueryResult<TuningReviewPage> {
  return useQuery({
    queryKey: tuningKeys.review(),
    queryFn: ({ signal }) => apiClient.get<TuningReviewPage>(TUNING_ENDPOINTS.review, { signal }),
  });
}

/** Stored recommendations, open or decided. */
export function useRecommendations(
  status?: RecommendationStatus,
): UseQueryResult<TuningRecommendationPage> {
  return useQuery({
    queryKey: tuningKeys.recommendationList(status ?? "all"),
    queryFn: ({ signal }) =>
      apiClient.get<TuningRecommendationPage>(TUNING_ENDPOINTS.recommendations, {
        signal,
        query: { status },
      }),
  });
}

// ── Mutations ────────────────────────────────────────────────────────

function useTuningInvalidator(): (options?: { readonly touchesRules?: boolean }) => Promise<void> {
  const queryClient = useQueryClient();

  return async ({ touchesRules = false } = {}): Promise<void> => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: tuningKeys.all }),
      ...(touchesRules
        ? [
            queryClient.invalidateQueries({ queryKey: ruleKeys.lists() }),
            queryClient.invalidateQueries({ queryKey: ruleKeys.changeRequests() }),
            // The catalogue reports the thresholds in force.
            queryClient.invalidateQueries({ queryKey: ["meta", "rules"] }),
          ]
        : []),
    ]);
  };
}

/** Recompute proposals from the recorded dispositions. */
export function useGenerateRecommendations(): UseMutationResult<TuningGenerateResult, Error, void> {
  const invalidate = useTuningInvalidator();

  return useMutation({
    mutationFn: () => apiClient.post<TuningGenerateResult>(TUNING_ENDPOINTS.recommendations, {}),
    onSuccess: async () => {
      await invalidate();
    },
  });
}

export interface DecisionInput {
  readonly recommendationId: string;
  readonly reason: string;
}

/**
 * Hand a proposal to rule administration.
 *
 * Whether it applies or waits is the rule domain's decision, taken from
 * the parameter's declared direction — this hook only reports which
 * happened.
 */
export function useApplyRecommendation(): UseMutationResult<
  TuningApplyResult,
  Error,
  DecisionInput
> {
  const invalidate = useTuningInvalidator();

  return useMutation({
    mutationFn: (input: DecisionInput) =>
      apiClient.post<TuningApplyResult>(TUNING_ENDPOINTS.apply(input.recommendationId), {
        reason: input.reason,
      }),
    onSuccess: async () => {
      await invalidate({ touchesRules: true });
    },
  });
}

/** Record that the team accepts this rule's noise, and why. */
export function useDismissRecommendation(): UseMutationResult<
  TuningRecommendation,
  Error,
  DecisionInput
> {
  const invalidate = useTuningInvalidator();

  return useMutation({
    mutationFn: (input: DecisionInput) =>
      apiClient.post<TuningRecommendation>(TUNING_ENDPOINTS.dismiss(input.recommendationId), {
        reason: input.reason,
      }),
    onSuccess: async () => {
      await invalidate();
    },
  });
}
