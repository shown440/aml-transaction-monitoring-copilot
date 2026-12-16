/**
 * TanStack Query configuration.
 *
 * Two decisions worth stating.
 *
 * **Never retry a 4xx.** The default retries everything three times. A
 * 401, 403 or 422 will fail identically every time, so retrying only
 * delays the error the analyst needs to see — and on a rate-limited
 * endpoint it makes the throttling worse.
 *
 * **A short staleTime.** An alert queue is shared: another analyst may
 * have taken or closed a case seconds ago. Thirty seconds is long enough
 * to avoid refetching on every tab switch and short enough that two
 * people are not working the same case for long.
 */

import { QueryClient } from "@tanstack/react-query";

import { ApiError } from "@/shared/api/client";

const THIRTY_SECONDS = 30_000;
const FIVE_MINUTES = 300_000;
const MAX_RETRIES = 2;

export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: THIRTY_SECONDS,
        gcTime: FIVE_MINUTES,
        refetchOnWindowFocus: true,
        // Not on every mount: navigating back to the queue should show
        // the cached page immediately rather than a skeleton.
        refetchOnMount: false,
        retry: (failureCount, error) => {
          if (error instanceof ApiError && !error.isRetryable) return false;
          return failureCount < MAX_RETRIES;
        },
        retryDelay: (attempt) => Math.min(1000 * 2 ** attempt, 8000),
      },
      mutations: {
        // A mutation is a deliberate action — a status change, a
        // disposition. Retrying it automatically could double-apply
        // something the analyst only meant to do once.
        retry: false,
      },
    },
  });
}
