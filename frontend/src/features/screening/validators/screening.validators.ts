/**
 * Validation for a pasted screening batch.
 *
 * ## Why the amount must be a string
 *
 * The backend's `MoneyDecimal` rejects a JSON float outright. That is not
 * fussiness: `0.1 + 0.2` is `0.30000000000000004` in IEEE-754, and a rule
 * that fires at exactly ten lakh must not depend on which side of the
 * threshold the rounding error lands. Money travels as an exact decimal
 * string end to end, so `"1000000.00"` is accepted and `1000000.00` is
 * not — and catching that here, with an explanation, is far kinder than
 * returning a 422 that says `Input should be a valid string`.
 *
 * The rest of the shape is checked loosely on purpose. The server is the
 * authority on every field, and a strict mirror of `TransactionIn` here
 * would reject a valid batch the day a field is added to the backend.
 * What this validates is the handful of mistakes a human makes while
 * pasting: malformed JSON, an object instead of an array, an empty batch,
 * one too large for the browser, and a float amount.
 */

import { z } from "zod";

import { MAX_PASTED_TRANSACTIONS } from "@/features/screening/constants/api-endpoints";

/** Accepts an exact decimal string. Rejects a float, with the reason. */
const moneyStringSchema = z
  .string({
    invalid_type_error:
      "Send the amount as a quoted decimal string, e.g. \"1000000.00\". A JSON number is a float and is refused.",
    required_error: "Each transaction needs an amount.",
  })
  .regex(/^-?\d+(\.\d{1,2})?$/u, "An amount looks like \"1000000.00\" — digits, with up to two decimal places.");

/**
 * The fields the paste box insists on. Everything else is passed through
 * untouched for the server to validate.
 */
const transactionSchema = z
  .object({
    txn_id: z.string().min(1, "Each transaction needs a txn_id."),
    account_no: z.string().min(1, "Each transaction needs an account_no."),
    customer_id: z.string().min(1, "Each transaction needs a customer_id."),
    occurred_at: z.string().min(1, "Each transaction needs an occurred_at timestamp."),
    amount: moneyStringSchema,
    txn_type: z.string().min(1, "Each transaction needs a txn_type."),
  })
  // Unknown keys are kept: channel, narration and counterparty fields all
  // have server-side defaults and are none of this check's business.
  .passthrough();

export const batchSchema = z
  .array(transactionSchema)
  .min(1, "A batch needs at least one transaction.")
  .max(
    MAX_PASTED_TRANSACTIONS,
    `This screen accepts up to ${MAX_PASTED_TRANSACTIONS.toLocaleString("en-US")} transactions. Larger batches go through the API.`,
  );

export interface ParsedBatch {
  readonly transactions: readonly Record<string, unknown>[];
  /** Human-readable problem, or `null` when the batch is usable. */
  readonly error: string | null;
}

/**
 * Parse and check pasted JSON.
 *
 * Returns the problem rather than throwing, because every caller wants to
 * render it next to the text area rather than handle an exception.
 */
export function parseBatch(text: string): ParsedBatch {
  const trimmed = text.trim();
  if (trimmed === "") {
    return { transactions: [], error: "Paste a JSON array of transactions." };
  }

  let parsed: unknown;
  try {
    parsed = JSON.parse(trimmed);
  } catch (error) {
    return {
      transactions: [],
      error: `That is not valid JSON: ${error instanceof Error ? error.message : "unparseable"}.`,
    };
  }

  // A batch wrapped in `{"transactions": [...]}` is the shape the API
  // wants, so accepting it saves a confusing failure for anyone who
  // copied a request body rather than a bare array.
  const candidate =
    Array.isArray(parsed) ||
    typeof parsed !== "object" ||
    parsed === null ||
    !("transactions" in parsed)
      ? parsed
      : (parsed as { transactions: unknown }).transactions;

  if (!Array.isArray(candidate)) {
    return { transactions: [], error: "Expected a JSON array of transaction objects." };
  }

  const result = batchSchema.safeParse(candidate);
  if (!result.success) {
    const issue = result.error.issues[0];
    const where =
      issue !== undefined && typeof issue.path[0] === "number"
        ? `Transaction ${String(issue.path[0] + 1)}: `
        : "";
    return {
      transactions: [],
      error: `${where}${issue?.message ?? "The batch is not in the expected shape."}`,
    };
  }

  return { transactions: result.data as Record<string, unknown>[], error: null };
}
