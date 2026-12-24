/**
 * Tests for the rule parameter validators.
 *
 * The comparison function is the one worth testing hard. It exists so a
 * bound check never converts a threshold to a JavaScript number, and the
 * cases below are the ones a `Number()` implementation gets wrong or
 * silently rounds.
 */

import { describe, expect, it } from "vitest";

import {
  compareDecimalStrings,
  parameterRules,
  toSubmittedValue,
  wouldLoosen,
} from "@/features/rules/validators/rules.validators";
import type { RuleObject } from "antd/es/form";

import type { RuleParameterSpec } from "@/shared/types/domain";

function spec(overrides: Partial<RuleParameterSpec> = {}): RuleParameterSpec {
  return {
    name: "ctr_threshold",
    label: "Reporting threshold",
    kind: "money",
    direction: "higher_is_looser",
    minimum: "1.00",
    maximum: "100000000.00",
    unit: "BDT",
    help_text: "",
    current: "1000000.00",
    ...overrides,
  };
}

describe("compareDecimalStrings", () => {
  it("orders by magnitude, not by string length", () => {
    expect(compareDecimalStrings("9", "10")).toBeLessThan(0);
    expect(compareDecimalStrings("100", "99.99")).toBeGreaterThan(0);
  });

  it("treats leading zeros as insignificant", () => {
    expect(compareDecimalStrings("007", "7")).toBe(0);
    expect(compareDecimalStrings("0000.50", "0.5")).toBe(0);
  });

  it("compares fractions of different widths", () => {
    expect(compareDecimalStrings("1.5", "1.50")).toBe(0);
    expect(compareDecimalStrings("1.5", "1.05")).toBeGreaterThan(0);
    expect(compareDecimalStrings("999999.99", "1000000.00")).toBeLessThan(0);
  });

  it("separates one paisa either side of a threshold", () => {
    // The distinction the whole money chain exists to preserve.
    expect(compareDecimalStrings("999999.99", "1000000.00")).toBeLessThan(0);
    expect(compareDecimalStrings("1000000.00", "1000000.00")).toBe(0);
    expect(compareDecimalStrings("1000000.01", "1000000.00")).toBeGreaterThan(0);
  });

  it("handles negatives on both sides", () => {
    expect(compareDecimalStrings("-5", "5")).toBeLessThan(0);
    expect(compareDecimalStrings("-5", "-10")).toBeGreaterThan(0);
    expect(compareDecimalStrings("-5.00", "-5")).toBe(0);
  });

  it("does not lose precision a float would", () => {
    // 0.1 + 0.2 !== 0.3 in binary floating point; these strings are exact.
    expect(compareDecimalStrings("0.30", "0.3")).toBe(0);
    // Beyond the 53-bit mantissa: both of these become the same double.
    expect(
      compareDecimalStrings("9007199254740993.00", "9007199254740992.00"),
    ).toBeGreaterThan(0);
  });
});

describe("toSubmittedValue", () => {
  it("keeps money as the exact string it was typed as", () => {
    expect(toSubmittedValue(spec(), " 1000000.00 ")).toBe("1000000.00");
  });

  it("sends counts as numbers, which are exact in JSON", () => {
    expect(toSubmittedValue(spec({ kind: "integer" }), "15")).toBe(15);
    expect(toSubmittedValue(spec({ kind: "hours" }), "48")).toBe(48);
  });

  it("normalises a country list to upper case without spaces", () => {
    expect(toSubmittedValue(spec({ kind: "country_list" }), " ir , kp,mm ")).toBe("IR,KP,MM");
  });

  it("drops empty entries from a country list", () => {
    expect(toSubmittedValue(spec({ kind: "country_list" }), "IR,,KP,")).toBe("IR,KP");
  });

  it("keeps a ratio as a string too", () => {
    // A ratio is not money, but it is still hashed into the audit chain.
    expect(toSubmittedValue(spec({ kind: "ratio" }), "0.85")).toBe("0.85");
  });

  it("keeps a multiplier as a string", () => {
    // Same reason as a ratio: the server holds it as a float and refuses
    // a JSON number, so the exact text the administrator typed travels.
    expect(toSubmittedValue(spec({ kind: "multiplier" }), "4.5")).toBe("4.5");
  });
});

describe("parameterRules", () => {
  /** Run the spec's validator and resolve to the message, or null. */
  async function check(parameter: RuleParameterSpec, value: string): Promise<string | null> {
    // The second rule is the kind-and-bounds validator; the first is the
    // required check. Narrowed because AntD's Rule is a union with a
    // render variant that carries no validator.
    const [, bounded] = parameterRules(parameter) as RuleObject[];
    if (bounded?.validator === undefined) return null;
    try {
      await bounded.validator({}, value, () => undefined);
      return null;
    } catch (error) {
      return error instanceof Error ? error.message : String(error);
    }
  }

  const multiplier = spec({
    name: "velocity_baseline_multiplier",
    label: "Multiple of the median day",
    kind: "multiplier",
    minimum: "1",
    maximum: "50",
    current: "4.0",
  });

  it("accepts a whole or fractional multiple", async () => {
    expect(await check(multiplier, "4")).toBeNull();
    expect(await check(multiplier, "4.5")).toBeNull();
  });

  it("refuses a multiplier that is not a number", async () => {
    expect(await check(multiplier, "four")).toMatch(/positive number/);
  });

  it("enforces the bounds the server declared", async () => {
    // Below one would set a detection limit beneath the behaviour it
    // measures, which fires on every ordinary day.
    expect(await check(multiplier, "0.5")).toMatch(/cannot be below 1/);
    expect(await check(multiplier, "60")).toMatch(/cannot be above 50/);
  });
});

describe("wouldLoosen", () => {
  it("counts a higher threshold as looser when that is the declared direction", () => {
    expect(wouldLoosen(spec(), "1000000.00", "5000000.00")).toBe(true);
    expect(wouldLoosen(spec(), "1000000.00", "800000.00")).toBe(false);
  });

  it("reverses for a parameter where lower is looser", () => {
    const outflow = spec({ kind: "ratio", direction: "lower_is_looser" });
    // A *lower* required outflow ratio catches more pass-through, so
    // raising it is the loosening here — the opposite of a threshold.
    expect(wouldLoosen(outflow, "0.85", "0.95")).toBe(false);
    expect(wouldLoosen(outflow, "0.85", "0.50")).toBe(true);
  });

  it("treats dropping a country as a loosening", () => {
    const countries = spec({ kind: "country_list", name: "high_risk_countries" });
    expect(wouldLoosen(countries, "IR,KP,MM", "IR,KP")).toBe(true);
  });

  it("does not treat adding a country as a loosening", () => {
    const countries = spec({ kind: "country_list", name: "high_risk_countries" });
    expect(wouldLoosen(countries, "IR,KP", "IR,KP,MM")).toBe(false);
  });

  it("ignores order and case in a country list", () => {
    const countries = spec({ kind: "country_list", name: "high_risk_countries" });
    expect(wouldLoosen(countries, "IR,KP", "kp, ir")).toBe(false);
  });

  it("is false when nothing moved", () => {
    expect(wouldLoosen(spec(), "1000000.00", "1000000.00")).toBe(false);
  });
});
