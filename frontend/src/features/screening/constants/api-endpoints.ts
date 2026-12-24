/**
 * Screening endpoints.
 *
 * `rulesOnly` and `full` are separate routes on the backend for an
 * architectural reason worth preserving in the UI: the first runs the
 * rule engine with no model, no network and no writes, and the second is
 * the whole pipeline. Pointing a reviewer at the deterministic one is the
 * clearest way to show that the verdict does not come from an LLM.
 */

export const SCREENING_ENDPOINTS = {
  rulesOnly: "/screen/rules-only",
  full: "/screen",
  catalogue: "/rules",
} as const;

/** Mirrors `MAX_BATCH_TRANSACTIONS` in the backend's constants. */
export const MAX_BATCH_TRANSACTIONS = 50_000;

/**
 * How many transactions the paste box accepts.
 *
 * Far below the API's cap, and deliberately so: this screen exists to
 * show the engine on a readable batch, and a browser asked to parse,
 * validate and render fifty thousand pasted rows would lock the tab.
 * Volume runs go through the API directly.
 */
export const MAX_PASTED_TRANSACTIONS = 2_000;
