/**
 * Adapt a Zod schema into an Ant Design form rule.
 *
 * AntD rules want a validator returning a promise that rejects with a
 * message. Wrapping Zod rather than hand-writing AntD rules keeps one
 * definition per field, so the schema used for a programmatic check and
 * the rule shown in the form cannot disagree.
 *
 * Shared rather than per-feature because it carries no domain knowledge —
 * it is glue between two libraries, and a second copy of it in another
 * feature would be the same ten lines.
 */

import type { ZodType } from "zod";

export function zodRule(schema: ZodType<unknown>) {
  return {
    // Not `async`: there is nothing to await, and AntD only needs a
    // promise that settles. A rejected one is how a rule reports failure.
    validator: (_rule: unknown, value: unknown): Promise<void> => {
      // `required` is a separate rule, so an empty field is that rule's
      // business and this one stays quiet rather than piling on.
      if (value === undefined || value === null || value === "") return Promise.resolve();
      const result = schema.safeParse(value);
      if (result.success) return Promise.resolve();
      return Promise.reject(new Error(result.error.issues[0]?.message ?? "Invalid value."));
    },
  };
}
