/**
 * Monetary arithmetic and formatting. The only module allowed to do either.
 *
 * ## The contract
 *
 * The API sends every amount twice: as an exact decimal **string**
 * (`"2500000.55"`) and as integer **minor units** (`250000055` paisa).
 *
 * All arithmetic happens on the integer. JavaScript numbers are IEEE-754
 * doubles, so `0.1 + 0.2 !== 0.3`; summing a page of decimal amounts
 * drifts, and a total that disagrees with PostgreSQL by a paisa is a
 * figure nobody can reconcile. Integers up to `Number.MAX_SAFE_INTEGER`
 * are exact, and the backend caps a single amount at ~1 trillion taka, so
 * paisa stay two orders of magnitude inside that limit.
 *
 * The decimal string is for display only, and is never parsed back into a
 * number — `parseFloat("2500000.55")` reintroduces exactly the drift this
 * design exists to avoid.
 */

import { locale } from "@/shared/config/environment";

/** Integer paisa. A branded type, so a plain number cannot be passed by mistake. */
export type Paisa = number & { readonly __brand: "paisa" };

const MINOR_UNITS_PER_MAJOR = 100;

/** Largest exactly-representable integer. Guards against silent drift. */
const MAX_SAFE = Number.MAX_SAFE_INTEGER;

export class MoneyError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "MoneyError";
  }
}

/**
 * Validate an integer paisa value from the API.
 *
 * @throws MoneyError on a non-integer or an amount past the safe range —
 *   either means precision has already been lost upstream, and rounding
 *   it away here would hide that rather than fix it.
 */
export function toPaisa(minorUnits: number): Paisa {
  if (!Number.isInteger(minorUnits)) {
    throw new MoneyError(
      `Expected integer minor units, received ${String(minorUnits)}. ` +
        "Amounts must cross the API as integer paisa.",
    );
  }
  if (Math.abs(minorUnits) > MAX_SAFE) {
    throw new MoneyError(`Amount ${String(minorUnits)} exceeds the exact integer range.`);
  }
  return minorUnits as Paisa;
}

/** Exact sum. Safe over a whole page of rows. */
export function sumPaisa(amounts: readonly Paisa[]): Paisa {
  let total = 0;
  for (const amount of amounts) {
    total += amount;
    if (Math.abs(total) > MAX_SAFE) {
      throw new MoneyError("Running total exceeded the exact integer range.");
    }
  }
  return total as Paisa;
}

export function addPaisa(left: Paisa, right: Paisa): Paisa {
  return toPaisa(left + right);
}

export function subtractPaisa(left: Paisa, right: Paisa): Paisa {
  return toPaisa(left - right);
}

/**
 * Apply a percentage, rounding half-up to the nearest paisa.
 *
 * Returns paisa rather than a fraction, so a share of an amount is still
 * an exact amount and can be summed with others.
 */
export function percentOfPaisa(amount: Paisa, percent: number): Paisa {
  return toPaisa(Math.round((amount * percent) / 100));
}

/**
 * Ratio of two amounts as a plain number.
 *
 * A ratio is not money, so a float is correct here. Returns 0 on a zero
 * denominator: an account with no credits is ordinary data, not an error.
 */
export function ratioOfPaisa(numerator: Paisa, denominator: Paisa): number {
  if (denominator === 0) return 0;
  return numerator / denominator;
}

/**
 * South Asian 2-2-3 digit grouping: `1234567` → `12,34,567`.
 *
 * A Bangladeshi compliance officer reads this at a glance; `1,234,567`
 * makes them count digits, which is how a figure gets misread into a
 * filing.
 */
function groupLakhCrore(integerPart: string): string {
  if (integerPart.length <= 3) return integerPart;

  const last3 = integerPart.slice(-3);
  let rest = integerPart.slice(0, -3);
  const pairs: string[] = [];

  while (rest.length > 2) {
    pairs.unshift(rest.slice(-2));
    rest = rest.slice(0, -2);
  }
  if (rest.length > 0) pairs.unshift(rest);

  return [...pairs, last3].join(",");
}

interface FormatOptions {
  /** Prefix the currency symbol. Default `true`. */
  readonly withSymbol?: boolean;
  /** Show paisa. Default `true`; `false` rounds to whole units for compact views. */
  readonly withDecimals?: boolean;
}

/**
 * Format integer paisa for display.
 *
 * Never parse the result back — {@link toPaisa} takes the raw value.
 */
export function formatPaisa(amount: Paisa, options: FormatOptions = {}): string {
  const { withSymbol = true, withDecimals = true } = options;

  const negative = amount < 0;
  const absolute = Math.abs(amount);
  const major = Math.trunc(absolute / MINOR_UNITS_PER_MAJOR);
  const minor = absolute % MINOR_UNITS_PER_MAJOR;

  const integerPart = locale.useLakhCroreGrouping
    ? groupLakhCrore(String(major))
    : major.toLocaleString("en-US");

  const decimalPart = withDecimals ? `.${String(minor).padStart(2, "0")}` : "";
  const symbol = withSymbol ? `${locale.currencySymbol} ` : "";

  return `${negative ? "-" : ""}${symbol}${integerPart}${decimalPart}`;
}

/**
 * Abbreviated amount for dense views: `৳ 38.00L`, `৳ 1.25Cr`.
 *
 * Lakh and crore rather than K/M/B, because that is the scale a
 * Bangladeshi analyst thinks in. Display only — never for a filing, where
 * the exact figure is required.
 */
export function formatPaisaCompact(amount: Paisa): string {
  const major = Math.abs(amount) / MINOR_UNITS_PER_MAJOR;
  const sign = amount < 0 ? "-" : "";
  const symbol = locale.currencySymbol;

  if (major >= 10_000_000) return `${sign}${symbol} ${(major / 10_000_000).toFixed(2)}Cr`;
  if (major >= 100_000) return `${sign}${symbol} ${(major / 100_000).toFixed(2)}L`;
  if (major >= 1_000) return `${sign}${symbol} ${(major / 1_000).toFixed(1)}K`;
  return formatPaisa(amount, { withDecimals: false });
}

/**
 * Display an exact decimal string from the API without parsing it.
 *
 * Used where the API supplied only the string form — inside a rule's
 * evidence payload, for instance. Re-grouping the digits is a string
 * operation, so no float is involved.
 */
export function formatDecimalString(value: string, withSymbol = true): string {
  const trimmed = value.trim();
  if (!/^-?\d+(\.\d+)?$/.test(trimmed)) return value;

  const negative = trimmed.startsWith("-");
  const unsigned = negative ? trimmed.slice(1) : trimmed;
  const [integerPart = "0", decimalPart = "00"] = unsigned.split(".");

  const grouped = locale.useLakhCroreGrouping
    ? groupLakhCrore(integerPart)
    : Number(integerPart).toLocaleString("en-US");

  const symbol = withSymbol ? `${locale.currencySymbol} ` : "";
  return `${negative ? "-" : ""}${symbol}${grouped}.${decimalPart.padEnd(2, "0").slice(0, 2)}`;
}

/** Paisa → major units, for charts only. Never for a displayed figure. */
export function paisaToChartValue(amount: Paisa): number {
  return amount / MINOR_UNITS_PER_MAJOR;
}
