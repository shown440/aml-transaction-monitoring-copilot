/**
 * Shared presentational components.
 *
 * Risk level, reporting obligation and narrative provenance all get a
 * dedicated badge, because each carries a distinction the UI must not
 * blur:
 *
 * - **CTR vs STR** are independent. A threshold breach is mandatorily
 *   reportable without being suspicious, and showing one badge for both
 *   would teach the analyst the wrong model of their own obligations.
 * - **A model narrative vs a template** must be distinguishable at a
 *   glance, so nobody transmits template text believing a model wrote it,
 *   or vice versa.
 */

import { Tag, Tooltip } from "antd";
import type { ReactNode } from "react";

import { theme } from "@/shared/config/environment";
import type { AlertStatus, NarrativeStatus, RiskLevel } from "@/shared/types/domain";
import { humanise } from "@/shared/utils/format";

/** Risk level, coloured from the configurable semantic palette. */
export function RiskBadge({
  level,
  score,
}: {
  level: RiskLevel;
  score?: number;
}): ReactNode {
  const label = level.toUpperCase();
  return (
    <Tag
      color={theme.risk[level]}
      style={{ fontWeight: 600, letterSpacing: "0.02em", margin: 0 }}
    >
      {score === undefined ? label : `${label} · ${String(score)}`}
    </Tag>
  );
}

const STATUS_COLOR: Record<AlertStatus, string> = {
  open: "blue",
  in_review: "geekblue",
  escalated: "orange",
  pending_approval: "gold",
  filed: "green",
  closed_false_positive: "default",
  closed_no_action: "default",
};

export function StatusBadge({ status }: { status: AlertStatus }): ReactNode {
  return (
    <Tag color={STATUS_COLOR[status]} style={{ margin: 0 }}>
      {humanise(status)}
    </Tag>
  );
}

/**
 * Reporting obligations, as two independent badges.
 *
 * Deliberately not collapsed into one "reportable" flag: conflating them
 * produces either over-filing or under-filing, and it is the most common
 * modelling error in this domain.
 */
export function ObligationBadges({
  requiresCtr,
  requiresStr,
  regulator = "the regulator",
}: {
  requiresCtr: boolean;
  requiresStr: boolean;
  regulator?: string;
}): ReactNode {
  if (!requiresCtr && !requiresStr) {
    return <span className="text-slate-400">—</span>;
  }
  return (
    <span className="flex gap-1">
      {requiresCtr ? (
        <Tooltip
          title={`Cash Transaction Report: a published threshold was crossed. Mandatory for ${regulator}, and not in itself a finding of suspicion.`}
        >
          <Tag color="cyan" style={{ margin: 0 }}>
            CTR
          </Tag>
        </Tooltip>
      ) : null}
      {requiresStr ? (
        <Tooltip
          title={`Suspicious Transaction Report: the aggregate pattern warrants a report to ${regulator}. A judgement, independent of the CTR threshold.`}
        >
          <Tag color="volcano" style={{ margin: 0 }}>
            STR
          </Tag>
        </Tooltip>
      ) : null}
    </span>
  );
}

/** Where a narrative came from — model, template, or a rejected draft. */
export function NarrativeSourceBadge({
  status,
  modelUsed,
}: {
  status: NarrativeStatus;
  modelUsed: string;
}): ReactNode {
  const presentation: Record<NarrativeStatus, { color: string; label: string; help: string }> = {
    generated: {
      color: "green",
      label: "Model draft",
      help: `Drafted by ${modelUsed}. Every monetary figure was checked against the rule evidence before this was shown.`,
    },
    fallback: {
      color: "orange",
      label: "Template",
      help: "The model was unavailable, so this was built from the rule evidence. The alert and its evidence are unaffected — only the prose is less polished.",
    },
    guardrail_rejected: {
      color: "red",
      label: "Draft rejected",
      help: "The model cited a figure absent from the evidence, so its draft was discarded and this template was used instead.",
    },
    pending: { color: "default", label: "Pending", help: "Queued for drafting." },
    failed: {
      color: "red",
      label: "Failed",
      help: "Drafting failed. The rule findings below remain complete and actionable.",
    },
  };

  const { color, label, help } = presentation[status];
  return (
    <Tooltip title={help}>
      <Tag color={color} style={{ margin: 0 }}>
        {label}
      </Tag>
    </Tooltip>
  );
}

