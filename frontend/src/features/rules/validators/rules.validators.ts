/**
 * Client-side validation for rule parameters.
 *
 * This is a convenience, not a control. The server coerces and
 * bound-checks every value against the template's own `ParamSpec` list and
 * refuses anything it does not like, and that is the check that counts —
 * a browser is not a place to enforce a regulatory threshold. What these
 * rules buy is an error shown next to the field instead of a 422 after
 * submission.
 *
 * The one thing the UI must get exactly right is the *form* of the value
 * it sends. Money and ratios go over the wire as exact decimal strings,
 * never as JavaScript numbers: `0.1 + 0.2` is famously not `0.3`, and a
 * threshold that arrives carrying a float's representation error would
 * decide whether a transaction gets reported.
 */

import type { Rule } from "antd/es/form";

import {
  RULE_REASON_MAX_LENGTH,
  RULE_REASON_MIN_LENGTH,
} from "@/features/rules/constants/api-endpoints";
import type { RuleParameterSpec } from "@/shared/types/domain";

/**
 * A form field's value as text, without `[object Object]` surprises.
 *
 * AntD hands a validator `unknown`. Every field on this form is an
 * `<Input>`, so the value is a string in practice — but stringifying
 * blindly would turn an unexpected shape into `"[object Object]"` and
 * then validate *that*, which passes a pattern test for nothing.
 */
function asText(value: unknown): string {
  if (typeof value === "string") return value.trim();
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  return "";
}

/** Digits with at most two decimal places, optionally signed. */
const MONEY_PATTERN = /^-?\d+(\.\d{1,2})?$/;
const INTEGER_PATTERN = /^-?\d+$/;
const RATIO_PATTERN = /^-?\d+(\.\d+)?$/;
/**
 * A similarity threshold: 0–1 with at most four decimal places, which is
 * what the matcher quantises its scores to. Accepting five would let an
 * administrator type a precision the server silently rounds away.
 */
const SIMILARITY_PATTERN = /^(0(\.\d{1,4})?|1(\.0{1,4})?)$/;
/**
 * A multiplier: a positive decimal with at most two places. Unbounded
 * here on purpose — how large a multiple is sensible is the parameter's
 * own `maximum`, checked below against the same bound the server holds.
 */
const MULTIPLIER_PATTERN = /^\d+(\.\d{1,2})?$/;
const COUNTRY_LIST_PATTERN = /^[A-Za-z]{2}(\s*,\s*[A-Za-z]{2})*$/;

/**
 * Compare two decimal strings without converting them to numbers.
 *
 * Returns a negative number when `left` is smaller. Parsing to `Number`
 * first would be simpler and would also discard precision on exactly the
 * values this exists to protect.
 */
export function compareDecimalStrings(left: string, right: string): number {
  const [leftWhole = "0", leftFraction = ""] = left.replace("+", "").split(".");
  const [rightWhole = "0", rightFraction = ""] = right.replace("+", "").split(".");

  const negative = leftWhole.startsWith("-");
  if (negative !== rightWhole.startsWith("-")) return negative ? -1 : 1;

  const sign = negative ? -1 : 1;
  const strip = (value: string): string => value.replace("-", "").replace(/^0+(?=\d)/, "");
  const leftDigits = strip(leftWhole);
  const rightDigits = strip(rightWhole);

  if (leftDigits.length !== rightDigits.length) {
    return leftDigits.length < rightDigits.length ? -sign : sign;
  }
  if (leftDigits !== rightDigits) return leftDigits < rightDigits ? -sign : sign;

  const width = Math.max(leftFraction.length, rightFraction.length);
  const leftPadded = leftFraction.padEnd(width, "0");
  const rightPadded = rightFraction.padEnd(width, "0");
  if (leftPadded === rightPadded) return 0;
  return leftPadded < rightPadded ? -sign : sign;
}

/** Normalise a submitted value to the string form the API expects. */
export function toSubmittedValue(spec: RuleParameterSpec, raw: unknown): string | number {
  const text = asText(raw);
  switch (spec.kind) {
    case "integer":
    case "hours":
      // Counts are exact in JSON, so they travel as numbers.
      return Number.parseInt(text, 10);
    case "country_list":
      return text
        .split(",")
        .map((code) => code.trim().toUpperCase())
        .filter((code) => code.length > 0)
        .join(",");
    default:
      // Money, ratios, multipliers and similarity thresholds: exact
      // strings, untouched.
      // A JSON number here would arrive as a float, and a float threshold
      // is refused by the server for the same reason money is.
      return text;
  }
}

/**
 * The validation rules for one parameter, built from its server spec.
 *
 * Returned as AntD rules rather than applied imperatively so the form
 * shows each message under its own field.
 */
export function parameterRules(spec: RuleParameterSpec): Rule[] {
  const rules: Rule[] = [{ required: true, message: `${spec.label} is required.` }];

  rules.push({
    validator: (_rule, value: unknown) => {
      const text = asText(value);
      if (text === "") return Promise.resolve();

      switch (spec.kind) {
        case "money":
          if (!MONEY_PATTERN.test(text)) {
            return Promise.reject(
              new Error(`${spec.label} must be an amount with at most two decimal places.`),
            );
          }
          break;
        case "integer":
        case "hours":
          if (!INTEGER_PATTERN.test(text)) {
            return Promise.reject(new Error(`${spec.label} must be a whole number.`));
          }
          break;
        case "ratio":
          if (!RATIO_PATTERN.test(text)) {
            return Promise.reject(new Error(`${spec.label} must be a decimal fraction.`));
          }
          break;
        case "multiplier":
          if (!MULTIPLIER_PATTERN.test(text)) {
            return Promise.reject(
              new Error(`${spec.label} must be a positive number, such as 4 or 4.5.`),
            );
          }
          break;
        case "similarity":
          if (!SIMILARITY_PATTERN.test(text)) {
            return Promise.reject(
              new Error(`${spec.label} must be between 0 and 1, with at most four decimal places.`),
            );
          }
          break;
        case "country_list":
          if (!COUNTRY_LIST_PATTERN.test(text)) {
            return Promise.reject(
              new Error(`${spec.label} must be two-letter country codes, comma separated.`),
            );
          }
          return Promise.resolve();
      }

      if (spec.minimum !== null && compareDecimalStrings(text, spec.minimum) < 0) {
        return Promise.reject(new Error(`${spec.label} cannot be below ${spec.minimum}.`));
      }
      if (spec.maximum !== null && compareDecimalStrings(text, spec.maximum) > 0) {
        return Promise.reject(new Error(`${spec.label} cannot be above ${spec.maximum}.`));
      }
      return Promise.resolve();
    },
  });

  return rules;
}

/**
 * Would this edit reduce detection?
 *
 * Used only to warn *before* submission — to tell an administrator their
 * change will need a second person's approval. The authoritative decision
 * is the server's, taken from the same declared direction, and the
 * response says what actually happened.
 */
export function wouldLoosen(spec: RuleParameterSpec, before: string, after: string): boolean {
  if (spec.kind === "country_list") {
    const codes = (value: string): Set<string> =>
      new Set(
        value
          .split(",")
          .map((code) => code.trim().toUpperCase())
          .filter((code) => code.length > 0),
      );
    const kept = codes(after);
    // Dropping a country stops screening it; adding one cannot loosen.
    return [...codes(before)].some((code) => !kept.has(code));
  }
  const direction = compareDecimalStrings(after, before);
  return spec.direction === "higher_is_looser" ? direction > 0 : direction < 0;
}

/** Every change needs a reason; it is stored on the audit entry. */
export const reasonRules: Rule[] = [
  { required: true, message: "A reason is required — it is recorded in the audit trail." },
  {
    min: RULE_REASON_MIN_LENGTH,
    message: `Please give at least ${String(RULE_REASON_MIN_LENGTH)} characters, so the entry is readable later.`,
  },
  { max: RULE_REASON_MAX_LENGTH, message: `At most ${String(RULE_REASON_MAX_LENGTH)} characters.` },
];
