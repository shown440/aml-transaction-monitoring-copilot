/**
 * How a proposal is read out loud.
 *
 * Kept away from the components because two of these decisions are not
 * cosmetic. A threshold is formatted by its *kind* — money with grouping
 * and a symbol, a ratio as a percentage, a count as a count — and a
 * refusal is rendered as a sentence rather than an enum, because
 * "no_separating_value" tells an administrator nothing and
 * "the confirmed false positives and true positives overlap" tells them
 * what to do next.
 */

import type { NoProposalReason, ParameterKind, TuningRefusal } from "@/shared/types/domain";
import { formatDecimalString } from "@/shared/utils/money";

/** A parameter value, in the units an administrator thinks in. */
export function formatParameter(value: string, kind: ParameterKind): string {
  switch (kind) {
    case "money":
      return formatDecimalString(value);
    case "ratio":
    case "similarity": {
      const parsed = Number(value);
      return Number.isFinite(parsed) ? `${(parsed * 100).toFixed(2)}%` : value;
    }
    case "multiplier": {
      const parsed = Number(value);
      // Trailing zeros dropped: "4x", not "4.0x". The stored value keeps
      // its precision; this is only how it reads on screen.
      return Number.isFinite(parsed) ? `${String(parsed)}x` : value;
    }
    case "hours":
      return `${value} h`;
    case "integer":
      return value;
    case "country_list":
      return value;
    default:
      return value;
  }
}

/** Plain-language reasons, so nobody has to read an enum. */
const REASON_TEXT: Readonly<Record<NoProposalReason, string>> = {
  too_few_dispositions: "Not enough dispositioned alerts yet to say anything about this rule.",
  too_few_false_positives:
    "Analysts have not confirmed enough false positives to justify moving a threshold.",
  no_observable_parameter:
    "This parameter is not a figure the evidence records, so nothing can be derived from it.",
  no_separating_value:
    "Confirmed false positives and confirmed true positives overlap, so no threshold separates them.",
  outside_parameter_bounds:
    "The value that would separate them falls outside this parameter's permitted range.",
  observation_not_in_evidence:
    "The alerts in this window do not carry the figure this parameter is compared against.",
};

export function describeRefusal(refusal: TuningRefusal): string {
  const base = REASON_TEXT[refusal.reason];
  if (typeof refusal.note === "string" && refusal.note.length > 0) {
    return `${base} ${refusal.note}`;
  }
  if (refusal.reason === "too_few_dispositions" && refusal.required !== undefined) {
    return `${base} ${String(refusal.dispositioned ?? 0)} recorded, ${String(refusal.required)} needed.`;
  }
  if (refusal.reason === "too_few_false_positives" && refusal.required !== undefined) {
    const found = refusal.false_positives ?? refusal.with_this_figure ?? 0;
    return `${base} ${String(found)} confirmed, ${String(refusal.required)} needed.`;
  }
  return base;
}

/**
 * Precision as a percentage, or the honest absence of one.
 *
 * `null` means no verdict has been recorded. Rendering that as "0%" would
 * say the rule is always wrong, which is the opposite of "nobody has
 * looked".
 */
export function formatPrecision(precision: string | null): string {
  if (precision === null) {
    return "—";
  }
  const parsed = Number(precision);
  return Number.isFinite(parsed) ? `${(parsed * 100).toFixed(1)}%` : precision;
}

/**
 * What applying this proposal would do, in one sentence.
 *
 * Always phrased in the past tense of the alerts already judged. The
 * figure is a count over recorded history, never a forecast, and the
 * wording has to stop an administrator reading it as one.
 */
export function describeEffect(
  hitsExcluded: number,
  alertsThatWouldNotExist: number,
  truePositivesRetained: number,
): string {
  return (
    `Of the alerts already dispositioned, ${String(hitsExcluded)} rule ` +
    `${hitsExcluded === 1 ? "hit" : "hits"} would not have fired and ` +
    `${String(alertsThatWouldNotExist)} ${alertsThatWouldNotExist === 1 ? "alert" : "alerts"} ` +
    `would not have been raised at all. All ${String(truePositivesRetained)} confirmed ` +
    `true ${truePositivesRetained === 1 ? "positive" : "positives"} would still have been caught.`
  );
}
