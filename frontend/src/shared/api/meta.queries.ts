/**
 * Service metadata and the rule catalogue.
 *
 * Both are configuration the backend owns: the institution name, the
 * regulator, the currency, and every rule threshold in force. The UI
 * renders what the API reports rather than hardcoding any of it, so
 * re-targeting a jurisdiction is an environment change on one service.
 */

import { useQuery, type UseQueryResult } from "@tanstack/react-query";

import { apiClient } from "@/shared/api/client";
import type { RuleCatalogue, ServiceMeta } from "@/shared/types/domain";

export const metaKeys = {
  all: ["meta"] as const,
  service: () => [...metaKeys.all, "service"] as const,
  rules: () => [...metaKeys.all, "rules"] as const,
} as const;

/** Branding, locale and capability flags. Effectively static per deploy. */
export function useServiceMeta(): UseQueryResult<ServiceMeta> {
  return useQuery({
    queryKey: metaKeys.service(),
    queryFn: ({ signal }) => apiClient.get<ServiceMeta>("/meta", { signal, root: true }),
    // Changes only on a redeploy, so there is no reason to refetch it.
    staleTime: Infinity,
    gcTime: Infinity,
  });
}

/**
 * The self-describing rule catalogue.
 *
 * Generated server-side from the live rule objects and the live settings,
 * so what this screen shows is by construction what the engine enforces.
 */
export function useRuleCatalogue(): UseQueryResult<RuleCatalogue> {
  return useQuery({
    queryKey: metaKeys.rules(),
    queryFn: ({ signal }) => apiClient.get<RuleCatalogue>("/rules", { signal }),
    staleTime: 600_000,
  });
}
