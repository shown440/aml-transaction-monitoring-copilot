/**
 * Renders a rule's structured evidence.
 *
 * Generic on purpose. Each rule emits a different payload, and
 * hand-writing a renderer per rule would mean adding an eighth rule
 * requires a frontend change — and would leave a new rule's evidence
 * invisible until someone noticed.
 *
 * The amount handling matters: evidence carries exact decimal **strings**
 * (`"3800000.00"`), never numbers, because the payload is hashed into the
 * alert's evidence fingerprint. They are formatted as strings here and
 * never parsed into a float, so what the analyst reads is byte-for-byte
 * what the engine hashed.
 */

import { Descriptions, Grid, Tag, Tooltip, Typography } from "antd";
import type { ReactNode } from "react";

import { formatDateTime, humanise } from "@/shared/utils/format";
import { formatDecimalString } from "@/shared/utils/money";

/** Keys holding a monetary decimal string. Formatted with the currency. */
const MONEY_KEYS = new Set([
  "amount",
  "threshold",
  "aggregate_amount",
  "credit_amount",
  "outflow_amount",
  "retained_amount",
  "band_floor",
  "excess_over_threshold",
  "day_total_amount",
  "observed_turnover",
  "declared_monthly_income",
  "expected_turnover",
  "inbound_amount",
  "outbound_amount",
  "multiple_of",
  "min_amount",
  // Network evidence (R010 / R011).
  "inbound_total",
  "outbound_total",
  "min_flow",
  "amount_sent",
  "amount_returned",
  "difference",
  "min_hop_amount",
]);

/** Keys holding an ISO timestamp. */
const TIMESTAMP_KEYS = new Set([
  "occurred_at",
  "credit_at",
  "window_start",
  "window_end",
  "first_at",
  "last_at",
  "first_txn_at",
  "last_txn_at",
  "first_exposure_at",
  "last_exposure_at",
  "period_start",
  "period_end",
]);

/**
 * Redundant minor-unit mirrors of a money field, plus the bulky nested
 * transaction list. Both are in the payload for the API's benefit; a
 * human reading the case does not need to see a value twice.
 */
const HIDDEN_KEYS = new Set([
  "amount_minor",
  "threshold_minor",
  "aggregate_amount_minor",
  "credit_amount_minor",
  "outflow_amount_minor",
  "day_total_amount_minor",
  "observed_turnover_minor",
  "declared_monthly_income_minor",
  "transactions",
  "outflow_transactions",
  "inbound_total_minor",
  "outbound_total_minor",
  "amount_sent_minor",
  "amount_returned_minor",
]);

/** Keys whose value is prose explaining a limitation, not a datum. */
const NOTE_KEYS = new Set(["attribution_note", "limitation", "basis"]);

/**
 * A primitive rendered as text, anything else as a stated fallback.
 *
 * Evidence is typed `unknown` by design — the renderer is generic so a new
 * rule needs no frontend change — and `String(someObject)` yields
 * "[object Object]", which is how a nested payload reads as a defect
 * rather than as data. Narrowing here keeps that impossible.
 */
function asText(value: unknown, fallback = "?"): string {
  if (typeof value === "string") return value;
  if (typeof value === "number" || typeof value === "boolean") return String(value);
  if (value === null || value === undefined) return fallback;
  return JSON.stringify(value);
}

function renderValue(key: string, value: unknown): ReactNode {
  if (value === null || value === undefined) return <span className="text-slate">—</span>;

  if (typeof value === "boolean") {
    return <Tag color={value ? "green" : "default"}>{value ? "yes" : "no"}</Tag>;
  }

  if (typeof value === "string") {
    if (MONEY_KEYS.has(key)) {
      return <span className="numeric-cell font-medium">{formatDecimalString(value)}</span>;
    }
    if (TIMESTAMP_KEYS.has(key)) {
      return <span className="text-xs">{formatDateTime(value)}</span>;
    }
    if (NOTE_KEYS.has(key)) {
      return (
        <Typography.Text type="secondary" italic className="text-xs">
          {value}
        </Typography.Text>
      );
    }
    return <span>{value}</span>;
  }

  if (typeof value === "number") {
    if (MONEY_KEYS.has(key)) {
      return <span className="numeric-cell">{formatDecimalString(String(value))}</span>;
    }
    return <span className="numeric-cell">{value.toLocaleString("en-US")}</span>;
  }

  if (Array.isArray(value)) {
    if (value.length === 0) return <span className="text-slate">none</span>;

    // Amount lists — R002's individual deposits, say — are the heart of a
    // structuring case and deserve to be legible rather than a blob.
    if (key === "individual_amounts" || key === "distinct_amounts") {
      return (
        <span className="flex flex-wrap gap-1">
          {value.map((item, index) => (
            <Tag key={index} className="numeric-cell" style={{ margin: 0 }}>
              {formatDecimalString(String(item), false)}
            </Tag>
          ))}
        </span>
      );
    }

    // The route a cycle took, as accounts in the order the money moved.
    // Rendered as a path rather than a list because the sequence *is* the
    // finding: A → B → C → A reads as a round trip, and three tags in a
    // row read as three unrelated accounts.
    if (key === "path") {
      return (
        <span className="flex flex-wrap items-center gap-1">
          {value.map((item, index) => (
            <span key={index} className="flex items-center gap-1">
              {index > 0 ? <span className="text-slate">→</span> : null}
              <Tag className="font-mono text-xs" style={{ margin: 0 }}>
                {asText(item)}
              </Tag>
            </span>
          ))}
        </span>
      );
    }

    // The legs of a cycle: one row each, from, to, amount and when. Each
    // leg is an object, and the generic branch below would render it as
    // "[object Object]" — which is how this renderer was found to drop
    // every nested row it was handed.
    if (key === "legs") {
      return (
        <span className="flex flex-col gap-1">
          {value.map((item, index) => {
            const leg = item as Record<string, unknown>;
            return (
              <span key={index} className="flex flex-wrap items-center gap-2 text-xs">
                <Tag className="font-mono" style={{ margin: 0 }}>
                  {asText(leg.from_account)}
                </Tag>
                <span className="text-slate">→</span>
                <Tag className="font-mono" style={{ margin: 0 }}>
                  {asText(leg.to_account)}
                </Tag>
                <span className="numeric-cell font-medium">
                  {formatDecimalString(asText(leg.amount, "0"))}
                </span>
                {typeof leg.occurred_at === "string" ? (
                  <span className="text-slate">{formatDateTime(leg.occurred_at)}</span>
                ) : null}
              </span>
            );
          })}
        </span>
      );
    }

    const shown = value.slice(0, 12);
    return (
      <span className="flex flex-wrap items-center gap-1">
        {shown.map((item, index) => (
          <Tag key={index} className="font-mono text-xs" style={{ margin: 0 }}>
            {asText(item)}
          </Tag>
        ))}
        {value.length > shown.length ? (
          <Tooltip title={`${String(value.length - shown.length)} more`}>
            <Tag style={{ margin: 0 }}>+{value.length - shown.length}</Tag>
          </Tooltip>
        ) : null}
      </span>
    );
  }

  // An unexpected nested object. Shown as JSON rather than dropped: in an
  // audit context, evidence the UI does not recognise must still be
  // visible to the analyst.
  return (
    <Typography.Text code className="text-xs">
      {JSON.stringify(value)}
    </Typography.Text>
  );
}

// A field that cannot be read at half width: a free-text note, or a list
// whose items wrap.
function isWide([key, value]: readonly [string, unknown]): boolean {
  return NOTE_KEYS.has(key) || Array.isArray(value);
}

export function EvidenceTable({
  evidence,
}: {
  evidence: Readonly<Record<string, unknown>>;
}): ReactNode {
  // One column on a phone, two from a tablet up.
  const screens = Grid.useBreakpoint();
  const entries = Object.entries(evidence).filter(([key]) => !HIDDEN_KEYS.has(key));

  if (entries.length === 0) {
    return <Typography.Text type="secondary">No structured evidence recorded.</Typography.Text>;
  }

  // The column count is resolved here rather than handed to antd as a
  // responsive object, because the span of every field has to agree with
  // it. A field declaring span 2 inside a one-column layout is exactly the
  // mismatch antd warns about, and a responsive span map does not fix it:
  // such a map resolves to nothing when no breakpoint matches, which is
  // every breakpoint under a test runner.
  const columns = screens.md === true ? 2 : 1;

  // Narrow fields first, then the wide ones, with notes last of all: a note
  // qualifies the figures above it, so it reads better after the facts.
  //
  // The order is not only presentation. antd lays a Descriptions out row by
  // row and clamps any item whose span is wider than the space left in the
  // current row — silently, apart from a console warning. So a full-width
  // field arriving after an odd number of half-width ones renders half
  // width and logs "Sum of column `span` in a line not match `column`".
  // Grouping the wide fields together means each of them starts a fresh
  // row, and the odd field out below closes the row before them.
  const narrow = entries.filter((entry) => !isWide(entry));
  const wide = [
    ...entries.filter((entry) => isWide(entry) && !NOTE_KEYS.has(entry[0])),
    ...entries.filter(([key]) => NOTE_KEYS.has(key)),
  ];

  const describe = ([key, value]: readonly [string, unknown], span: number) => ({
    key,
    label: <span className="text-xs">{humanise(key)}</span>,
    span,
    children: renderValue(key, value),
  });

  return (
    <Descriptions
      bordered
      size="small"
      column={columns}
      items={[
        ...narrow.map((entry, index) =>
          // An odd number of narrow fields would leave the last row half
          // empty. Letting the final one span the row keeps every row full
          // at every breakpoint, which is the condition antd is checking.
          describe(
            entry,
            index === narrow.length - 1 && narrow.length % columns !== 0 ? columns : 1,
          ),
        ),
        ...wide.map((entry) => describe(entry, columns)),
      ]}
    />
  );
}
