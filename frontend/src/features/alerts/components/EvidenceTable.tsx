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

import { Descriptions, Tag, Tooltip, Typography } from "antd";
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
]);

/** Keys whose value is prose explaining a limitation, not a datum. */
const NOTE_KEYS = new Set(["attribution_note", "limitation"]);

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

    const shown = value.slice(0, 12);
    return (
      <span className="flex flex-wrap items-center gap-1">
        {shown.map((item, index) => (
          <Tag key={index} className="font-mono text-xs" style={{ margin: 0 }}>
            {String(item)}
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

export function EvidenceTable({
  evidence,
}: {
  evidence: Readonly<Record<string, unknown>>;
}): ReactNode {
  const entries = Object.entries(evidence).filter(([key]) => !HIDDEN_KEYS.has(key));

  if (entries.length === 0) {
    return <Typography.Text type="secondary">No structured evidence recorded.</Typography.Text>;
  }

  // Notes last: they qualify the figures above them, so they read better
  // after the facts than before.
  const ordered = [
    ...entries.filter(([key]) => !NOTE_KEYS.has(key)),
    ...entries.filter(([key]) => NOTE_KEYS.has(key)),
  ];

  return (
    <Descriptions
      bordered
      size="small"
      column={{ xs: 1, sm: 1, md: 2, lg: 2, xl: 2 }}
      items={ordered.map(([key, value]) => ({
        key,
        label: <span className="text-xs">{humanise(key)}</span>,
        span: NOTE_KEYS.has(key) || Array.isArray(value) ? 2 : 1,
        children: renderValue(key, value),
      }))}
    />
  );
}
