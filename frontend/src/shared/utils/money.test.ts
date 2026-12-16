/**
 * Money tests.
 *
 * The float-drift test is the one that matters: it demonstrates, in
 * concrete numbers, the failure this module exists to prevent.
 */

import { describe, expect, it } from "vitest";

import {
  addPaisa,
  formatDecimalString,
  formatPaisa,
  formatPaisaCompact,
  MoneyError,
  percentOfPaisa,
  ratioOfPaisa,
  sumPaisa,
  toPaisa,
} from "@/shared/utils/money";

describe("integer paisa", () => {
  it("rejects a non-integer, because precision was already lost upstream", () => {
    expect(() => toPaisa(100.5)).toThrow(MoneyError);
  });

  it("rejects an amount past the exact integer range", () => {
    expect(() => toPaisa(Number.MAX_SAFE_INTEGER + 10)).toThrow(MoneyError);
  });

  it("accepts a valid integer", () => {
    expect(toPaisa(250_000_055)).toBe(250_000_055);
  });
});

describe("the drift this module prevents", () => {
  it("sums ten 0.10 amounts to exactly 1.00, where float arithmetic does not", () => {
    // Float: ten additions of 0.1 land at 0.9999999999999999, so a
    // `>= 1.00` threshold test fails on an amount that is exactly at it.
    let floatTotal = 0;
    for (let index = 0; index < 10; index += 1) floatTotal += 0.1;
    expect(floatTotal).toBeLessThan(1);
    expect(floatTotal).not.toBe(1);

    // Integer paisa: exact.
    const paisaTotal = sumPaisa(Array.from({ length: 10 }, () => toPaisa(10)));
    expect(paisaTotal).toBe(100);
    expect(paisaTotal).toBeGreaterThanOrEqual(100);
  });

  it("stays exact over a thousand additions", () => {
    const total = sumPaisa(Array.from({ length: 1000 }, () => toPaisa(1)));
    expect(total).toBe(1000);
  });

  it("adds without drift", () => {
    expect(addPaisa(toPaisa(1), toPaisa(2))).toBe(3);
  });
});

describe("percentages and ratios", () => {
  it("applies a percentage and returns exact paisa", () => {
    // 85% of 10,00,000.00 is exactly 8,50,000.00.
    expect(percentOfPaisa(toPaisa(100_000_000), 85)).toBe(85_000_000);
  });

  it("returns zero for a zero denominator rather than NaN", () => {
    // An account with no credits is ordinary data, not an error.
    expect(ratioOfPaisa(toPaisa(100), toPaisa(0))).toBe(0);
  });
});

describe("lakh-crore formatting", () => {
  it.each([
    [123_456_700, "12,34,567.00"],
    [10_000_000, "1,00,000.00"],
    [99_950, "999.50"],
    [1_000_000_000, "1,00,00,000.00"],
  ])("formats %i paisa as %s", (paisa, expected) => {
    expect(formatPaisa(toPaisa(paisa), { withSymbol: false })).toBe(expected);
  });

  it("includes the configured currency symbol by default", () => {
    expect(formatPaisa(toPaisa(100_000))).toContain("৳");
  });

  it("keeps the sign on a negative amount", () => {
    expect(formatPaisa(toPaisa(-100_000), { withSymbol: false })).toBe("-1,000.00");
    // With a symbol, the sign sits outside it: "-৳ 1,000.00".
    expect(formatPaisa(toPaisa(-100_000))).toBe("-৳ 1,000.00");
  });
});

describe("compact formatting", () => {
  it("uses lakh and crore, the scale a local analyst thinks in", () => {
    expect(formatPaisaCompact(toPaisa(380_000_000))).toContain("38.00L");
    expect(formatPaisaCompact(toPaisa(1_250_000_000))).toContain("1.25Cr");
  });
});

describe("decimal strings from the API", () => {
  it("formats without parsing, so no float is involved", () => {
    expect(formatDecimalString("3800000.00", false)).toBe("38,00,000.00");
  });

  it("preserves the exact paisa it was given", () => {
    expect(formatDecimalString("2500000.55", false)).toBe("25,00,000.55");
  });

  it("returns a non-numeric value unchanged rather than guessing", () => {
    expect(formatDecimalString("not-a-number")).toBe("not-a-number");
  });
});
