/**
 * Tests for the pasted-batch parser.
 *
 * The float case is the one that matters. A JSON number for an amount is
 * accepted by every JSON parser and then quietly carries a rounding error
 * into a threshold comparison, so the parser must refuse it by type
 * rather than by rounding it to something plausible.
 */

import { describe, expect, it } from "vitest";

import { parseBatch } from "@/features/screening/validators/screening.validators";

const VALID_TRANSACTION = {
  txn_id: "TXN0000000001",
  account_no: "0012345678901",
  customer_id: "CUS0000001",
  occurred_at: "2026-01-05T10:15:00Z",
  amount: "1200000.00",
  txn_type: "cash_deposit",
};

describe("parseBatch", () => {
  it("accepts a bare array of transactions", () => {
    const result = parseBatch(JSON.stringify([VALID_TRANSACTION]));

    expect(result.error).toBeNull();
    expect(result.transactions).toHaveLength(1);
  });

  it("accepts a request body, so a copied API payload works", () => {
    const result = parseBatch(JSON.stringify({ transactions: [VALID_TRANSACTION] }));

    expect(result.error).toBeNull();
    expect(result.transactions).toHaveLength(1);
  });

  it("keeps optional fields it does not know about", () => {
    // The server is the authority on the full shape. Stripping unknown
    // keys here would silently drop a field added to the backend.
    const result = parseBatch(
      JSON.stringify([{ ...VALID_TRANSACTION, channel: "agent", narration: "Counter deposit" }]),
    );

    expect(result.error).toBeNull();
    expect(result.transactions[0]).toMatchObject({
      channel: "agent",
      narration: "Counter deposit",
    });
  });

  it("refuses a float amount, and says why", () => {
    const result = parseBatch(
      // Not a string: this is what a naive exporter produces, and
      // 1200000.1 cannot be represented exactly in IEEE-754.
      '[{"txn_id":"T1","account_no":"A1","customer_id":"C1","occurred_at":"2026-01-05T10:15:00Z","amount":1200000.10,"txn_type":"cash_deposit"}]',
    );

    expect(result.transactions).toHaveLength(0);
    expect(result.error).toContain("decimal string");
  });

  it("refuses an amount with too many decimal places", () => {
    const result = parseBatch(
      JSON.stringify([{ ...VALID_TRANSACTION, amount: "1200000.123" }]),
    );

    expect(result.error).not.toBeNull();
  });

  it("names the offending transaction by position", () => {
    const result = parseBatch(
      JSON.stringify([VALID_TRANSACTION, { ...VALID_TRANSACTION, txn_id: "" }]),
    );

    expect(result.error).toContain("Transaction 2");
  });

  it("reports unparseable JSON rather than throwing", () => {
    const result = parseBatch("[{");

    expect(result.transactions).toHaveLength(0);
    expect(result.error).toContain("not valid JSON");
  });

  it("rejects an empty batch and empty input distinctly", () => {
    expect(parseBatch("   ").error).toContain("Paste a JSON array");
    expect(parseBatch("[]").error).toContain("at least one transaction");
  });

  it("rejects something that is not an array at all", () => {
    expect(parseBatch(JSON.stringify(VALID_TRANSACTION)).error).toContain("array");
  });
});
