/**
 * Dashboard: queue health, reporting obligations, rule effectiveness.
 *
 * The rule-effectiveness table is the one worth reading. It joins alerts
 * to analyst dispositions, so a rule that fires constantly and is cleared
 * as a false positive almost every time is visible as a number. That is
 * the evidence a threshold change should rest on, rather than someone's
 * impression that "R007 is noisy".
 *
 * Precision shows `—` until dispositions exist. A 0% reading on zero
 * reviews would be a fabricated statistic, and the whole point of this
 * panel is that its numbers are real.
 */

import { Alert, Card, Col, Progress, Row, Statistic, Table, Tag, Tooltip } from "antd";
import type { ColumnsType } from "antd/es/table";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";

import { paths } from "@/shared/config/paths";
import { useDashboardStats } from "@/features/alerts/api/alerts.queries";
import { useRuleCatalogue, useServiceMeta } from "@/shared/api/meta.queries";
import { ErrorState, PanelSkeleton } from "@/shared/components/states";
import type { RuleEffectiveness } from "@/shared/types/domain";
import { formatCount, formatPercent } from "@/shared/utils/format";
import { formatDecimalString } from "@/shared/utils/money";

export function DashboardPage(): ReactNode {
  const stats = useDashboardStats();
  const catalogue = useRuleCatalogue();
  const { data: meta } = useServiceMeta();

  if (stats.isPending) return <PanelSkeleton />;
  if (stats.isError) {
    return (
      <ErrorState
        error={stats.error}
        onRetry={() => {
          void stats.refetch();
        }}
      />
    );
  }

  const { alerts, transactions, rule_effectiveness: effectiveness } = stats.data;
  const regulator = meta?.branding.regulator_name ?? "the regulator";
  const scoreCap = catalogue.data?.risk_bands.score_cap ?? 100;

  const columns: ColumnsType<RuleEffectiveness> = [
    {
      title: "Rule",
      dataIndex: "rule_id",
      width: 90,
      render: (ruleId: string) => (
        <Link to={`${paths.rules}#${ruleId}`} className="font-mono">
          {ruleId}
        </Link>
      ),
    },
    { title: "Name", dataIndex: "rule_name", ellipsis: true },
    {
      title: "Alerts",
      dataIndex: "alerts",
      width: 90,
      align: "right",
      sorter: (left, right) => left.alerts - right.alerts,
      render: (value: number) => <span className="numeric-cell">{formatCount(value)}</span>,
    },
    {
      title: "Confirmed",
      dataIndex: "true_positives",
      width: 110,
      align: "right",
      render: (value: number) => <span className="numeric-cell">{formatCount(value)}</span>,
    },
    {
      title: "Cleared",
      dataIndex: "false_positives",
      width: 100,
      align: "right",
      render: (value: number) => <span className="numeric-cell">{formatCount(value)}</span>,
    },
    {
      title: (
        <Tooltip title="Confirmed as a share of all dispositioned alerts for this rule. Blank until an analyst has reviewed some — a 0% reading on zero reviews would be meaningless.">
          Precision
        </Tooltip>
      ),
      dataIndex: "precision",
      width: 130,
      align: "right",
      render: (precision: number | null) =>
        precision === null ? (
          <Tag style={{ margin: 0 }}>not yet reviewed</Tag>
        ) : (
          <Progress
            percent={Math.round(precision * 100)}
            size="small"
            status={precision < 0.4 ? "exception" : "normal"}
          />
        ),
    },
  ];

  return (
    <div className="flex flex-col gap-4">
      <Row gutter={[16, 16]}>
        <Col xs={24} sm={12} lg={6}>
          <Card>
            <Statistic title="Open alerts" value={alerts.open} />
            <div className="mt-1 text-xs text-slate">
              {formatCount(alerts.total_alerts)} total · {formatCount(alerts.in_review)} in review
            </div>
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card>
            <Statistic
              title="Critical + high"
              value={alerts.critical + alerts.high}
              valueStyle={{ color: "var(--risk-high)" }}
            />
            <div className="mt-1 text-xs text-slate">
              {formatCount(alerts.critical)} critical · {formatCount(alerts.high)} high
            </div>
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card>
            {/* Two numbers, not one. A CTR is mandatory on a threshold
                breach; an STR is a judgement. Collapsing them is the
                classic modelling error in this domain. */}
            <Statistic title={`${regulator} reports due`} value={alerts.ctr_required + alerts.str_required} />
            <div className="mt-1 text-xs text-slate">
              {formatCount(alerts.ctr_required)} CTR · {formatCount(alerts.str_required)} STR
            </div>
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card>
            <Statistic title="Average score" value={alerts.average_score} suffix={`/ ${String(scoreCap)}`} />
            <div className="mt-1 text-xs text-slate">
              {formatCount(alerts.pending_approval)} awaiting approval
            </div>
          </Card>
        </Col>
      </Row>

      <Row gutter={[16, 16]}>
        <Col xs={24} lg={8}>
          <Card title="Screened portfolio">
            <Statistic
              title="Transactions"
              value={transactions.transaction_count}
              formatter={(value) => formatCount(Number(value))}
            />
            <div className="mt-3 flex flex-col gap-1 text-sm">
              <div className="flex justify-between">
                <span className="text-slate">Accounts</span>
                <span className="numeric-cell">{formatCount(transactions.account_count)}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate">Gross turnover</span>
                {/* Formatted from the exact decimal string, never parsed
                    into a float. */}
                <span className="numeric-cell">
                  {transactions.total_amount === null
                    ? "—"
                    : formatDecimalString(transactions.total_amount)}
                </span>
              </div>
              <div className="flex justify-between">
                <span className="text-slate">Flag rate</span>
                <span className="numeric-cell">
                  {transactions.account_count === 0
                    ? "—"
                    : formatPercent(alerts.total_alerts / transactions.account_count)}
                </span>
              </div>
            </div>
          </Card>
        </Col>

        <Col xs={24} lg={16}>
          <Card
            title="Rule effectiveness"
            extra={
              <Link to={paths.rules} className="text-sm">
                Rule catalogue
              </Link>
            }
          >
            <Alert
              type="info"
              showIcon
              className="mb-3"
              message="Alerts joined to analyst dispositions. A rule with many alerts and low precision is costing review time — this is the evidence for retuning its threshold."
            />
            <Table<RuleEffectiveness>
              rowKey="rule_id"
              dataSource={[...effectiveness]}
              columns={columns}
              pagination={false}
              size="small"
            />
          </Card>
        </Col>
      </Row>
    </div>
  );
}
