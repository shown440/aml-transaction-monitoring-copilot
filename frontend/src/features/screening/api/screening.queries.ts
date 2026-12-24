/**
 * Ad-hoc screening: run a batch of transactions through the engine.
 *
 * Both routes are mutations rather than queries. They are explicit
 * actions an analyst takes, the full one writes to the database, and
 * neither should run on mount or refetch when the window regains focus —
 * which is exactly what a query would do.
 */

import { useMutation, useQueryClient, type UseMutationResult } from "@tanstack/react-query";

import { alertKeys } from "@/features/alerts/api/alerts.queries";
import { SCREENING_ENDPOINTS } from "@/features/screening/constants/api-endpoints";
import { apiClient, newIdempotencyKey } from "@/shared/api/client";
import type { ScreenedAlert, ScreeningResult } from "@/shared/types/domain";

export interface ScreenInput {
  /** Validated by the paste box; passed through as the API's own shape. */
  readonly transactions: readonly Record<string, unknown>[];
  readonly customers?: readonly Record<string, unknown>[] | undefined;
  /** Screening reference time. Omit for "now"; supply to replay a verdict. */
  readonly asOf?: string | undefined;
}

/**
 * The deterministic path: rules only, nothing stored.
 *
 * No model, no network beyond this call, no writes. Same input, same
 * output, every time — including each alert's `evidence_hash`. This is
 * the route to show someone who asks whether the LLM decides anything.
 *
 * Nothing is invalidated afterwards because nothing was persisted.
 */
export function useScreenRulesOnly(): UseMutationResult<
  readonly ScreenedAlert[],
  Error,
  ScreenInput
> {
  return useMutation({
    mutationFn: ({ transactions, customers, asOf }: ScreenInput) =>
      apiClient.post<readonly ScreenedAlert[]>(SCREENING_ENDPOINTS.rulesOnly, {
        transactions,
        customers: customers ?? [],
        ...(asOf !== undefined ? { as_of: asOf } : {}),
      }),
  });
}

export interface FullScreenInput extends ScreenInput {
  /** Draft narratives for the serious alerts. Needs the narrative layer. */
  readonly narrate: boolean;
  /** Store the run and its alerts, so they appear in the queue. */
  readonly persist: boolean;
}

/**
 * The full pipeline: ingest, rules, persist, narrate the serious alerts.
 *
 * Carries an `Idempotency-Key`. Without one, a client that times out
 * mid-run and retries creates a second screening run and double-counts
 * the ingest — which corrupts every detection metric derived from it. The
 * key is minted per attempt here, so a user who deliberately clicks "run"
 * twice gets two runs, while a retried request gets one.
 *
 * On success the alert queue and its statistics are invalidated, because
 * a persisted run puts new cases in front of every analyst.
 */
export function useScreenFullPipeline(): UseMutationResult<
  ScreeningResult,
  Error,
  FullScreenInput
> {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ transactions, customers, asOf, narrate, persist }: FullScreenInput) =>
      apiClient.post<ScreeningResult>(
        SCREENING_ENDPOINTS.full,
        {
          transactions,
          customers: customers ?? [],
          narrate,
          persist,
          ...(asOf !== undefined ? { as_of: asOf } : {}),
        },
        { idempotencyKey: newIdempotencyKey() },
      ),

    onSuccess: async (_data, variables) => {
      if (!variables.persist) return;
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: alertKeys.lists() }),
        queryClient.invalidateQueries({ queryKey: alertKeys.stats() }),
      ]);
    },
  });
}
