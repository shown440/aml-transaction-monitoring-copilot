/**
 * What a screening run produced.
 *
 * Shared by both runs on the page, because the deterministic route and
 * the full pipeline return the same alerts — the pipeline just adds run
 * statistics around them. Rendering them through one component is what
 * makes the comparison honest: an identical batch shows identical alerts
 * and identical evidence hashes whichever route produced them.
 *
 * Alert ids link to the case file only when the run was persisted. An
 * unpersisted alert has no page to open, and a link that 404s is worse
 * than no link.
 */

import { Alert, Card, Space, Statistic, Table, Tag, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import { type ReactNode } from "react";
import { Link } from "react-router-dom";

import { ObligationBadges, RiskBadge } from "@/shared/components/RiskBadge";
import { EmptyState } from "@/shared/components/states";
import { paths } from "@/shared/config/paths";
import type { ScreenedAlert, ScreeningResult } from "@/shared/types/domain";
import { formatCount, formatDuration, truncateHash } from "@/shared/utils/format";

interface ScreeningResultPanelProps {
  readonly alerts: readonly ScreenedAlert[];
  /** Present only for a full-pipeline run. */
  readonly run: ScreeningResult | null;
  readonly wasPersisted: boolean;
  readonly transactionCount: number;
}

export function ScreeningResultPanel({
  alerts,
  run,
  wasPersisted,
  transactionCount,
}: ScreeningResultPanelProps): ReactNode {
  const columns: ColumnsType<ScreenedAlert> = [
    {
      title: "Alert",
      dataIndex: "alert_id",
      width: 190,
      render: (alertId: string) =>
        wasPersisted ? (
          <Link to={paths.alertDetail(alertId)} className="font-mono text-xs">
            {alertId}
          </Link>
        ) : (
          <span className="font-mono text-xs">{alertId}</span>
        ),
    },
    {
      title: "Account",
      dataIndex: "account_no",
      width: 150,
      render: (value: string) => <span className="font-mono text-xs">{value}</span>,
    },
    {
      title: "Risk",
      key: "risk",
      width: 150,
      render: (_value, row) => <RiskBadge level={row.risk_level} score={row.total_score} />,
    },
    {
      title: "Rules",
      dataIndex: "rule_ids",
      render: (ruleIds: readonly string[], row) => (
        <Space size={2} wrap>
          {ruleIds.map((id) => (
            <Tag key={id} style={{ margin: 0 }}>
              {id}
              {/* Score contribution, so the total is visibly a sum of
                  named parts rather than a number from a model. */}
              {row.score_breakdown[id] !== undefined
                ? ` +${String(row.score_breakdown[id])}`
                : ""}
            </Tag>
          ))}
        </Space>
      ),
    },
    {
      title: "Reports",
      key: "reports",
      width: 130,
      // The same two badges the queue uses, so an obligation looks
      // identical wherever an analyst meets it.
      render: (_value, row) => (
        <ObligationBadges requiresCtr={row.requires_ctr} requiresStr={row.requires_str} />
      ),
    },
    {
      title: "Txns",
      key: "txns",
      width: 80,
      align: "right",
      render: (_value, row) => (
        <span className="numeric-cell">{formatCount(row.txn_ids.length)}</span>
      ),
    },
    {
      title: "Evidence hash",
      dataIndex: "evidence_hash",
      width: 140,
      render: (hash: string) => (
        <Typography.Text copyable={{ text: hash }} className="font-mono text-xs">
          {truncateHash(hash)}
        </Typography.Text>
      ),
    },
  ];

  return (
    <Space direction="vertical" size="middle" className="w-full">
      {run !== null ? (
        <Card size="small">
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-6">
            <Statistic title="Screened" value={formatCount(run.transactions_screened)} />
            <Statistic title="Accounts" value={formatCount(run.accounts_screened)} />
            <Statistic title="Alerts" value={formatCount(run.alerts_raised)} />
            <Statistic title="Flag rate" value={`${String(run.flag_rate_pct)}%`} />
            <Statistic title="Rules took" value={formatDuration(run.rules_duration_ms)} />
            <Statistic
              title="Model calls"
              value={formatCount(run.llm_calls_made)}
              // The architectural claim, as a number: how many
              // transactions reached a verdict without a model.
              suffix={
                <span className="text-xs text-slate">
                  / {formatCount(run.llm_calls_avoided)} avoided
                </span>
              }
            />
          </div>
        </Card>
      ) : (
        <Alert
          type="success"
          showIcon
          message="Deterministic run — nothing was stored"
          description={`${formatCount(transactionCount)} transactions screened by the rule engine alone: no model, no writes. Run it again on the same batch and every alert id and evidence hash will be identical.`}
        />
      )}

      <Table<ScreenedAlert>
        rowKey="alert_id"
        dataSource={[...alerts]}
        columns={columns}
        pagination={alerts.length > 20 ? { pageSize: 20, showSizeChanger: false } : false}
        size="small"
        scroll={{ x: 980 }}
        expandable={{
          // The rule hits are the reasoning. Collapsed by default so the
          // table stays readable, one click away because "why did this
          // fire?" is the next question every time.
          expandedRowRender: (row) => (
            <Space direction="vertical" size="small" className="w-full">
              {row.rule_hits.map((hit, index) => (
                <div key={`${hit.rule_id}-${String(index)}`} className="text-xs">
                  <Space size="small" wrap>
                    <Tag color="geekblue" style={{ margin: 0 }}>
                      {hit.rule_id}
                    </Tag>
                    <strong>{hit.rule_name}</strong>
                    <Tag style={{ margin: 0 }}>{hit.severity.toUpperCase()}</Tag>
                    <span className="text-slate">+{formatCount(hit.score)}</span>
                    <span className="text-slate">{hit.regulation_ref}</span>
                  </Space>
                </div>
              ))}
            </Space>
          ),
          rowExpandable: (row) => row.rule_hits.length > 0,
        }}
        locale={{
          emptyText: (
            <EmptyState description="No rule fired on this batch. That is a result, not a failure: the engine found nothing reportable." />
          ),
        }}
      />
    </Space>
  );
}
