/**
 * The rule catalogue.
 *
 * Every value on this screen is generated server-side from the live rule
 * objects and the live settings, so what is documented here is by
 * construction what the engine enforces. A hand-maintained rule table
 * drifts the first time a threshold changes — and a published threshold
 * that differs from the enforced one is exactly the discrepancy an
 * examiner looks for.
 */

import { Alert, Card, Col, Descriptions, Row, Space, Statistic, Table, Tag, Tooltip } from "antd";
import type { ColumnsType } from "antd/es/table";
import type { ReactNode } from "react";

import { useRuleCatalogue } from "@/shared/api/meta.queries";
import { RiskBadge } from "@/shared/components/RiskBadge";
import { ErrorState, PanelSkeleton } from "@/shared/components/states";
import type { RuleDescriptor } from "@/shared/types/domain";
import { humanise } from "@/shared/utils/format";

export function RulesPage(): ReactNode {
  const query = useRuleCatalogue();

  if (query.isPending) return <PanelSkeleton />;
  if (query.isError) {
    return (
      <ErrorState
        error={query.error}
        onRetry={() => {
          void query.refetch();
        }}
      />
    );
  }

  const catalogue = query.data;
  const bands = catalogue.risk_bands;

  const columns: ColumnsType<RuleDescriptor> = [
    {
      title: "Rule",
      dataIndex: "rule_id",
      width: 80,
      render: (ruleId: string) => (
        <span className="font-mono font-semibold" id={ruleId}>
          {ruleId}
        </span>
      ),
    },
    { title: "Name", dataIndex: "rule_name", width: 220 },
    {
      title: "Severity",
      dataIndex: "severity",
      width: 110,
      render: (_value, row) => <RiskBadge level={row.severity} />,
    },
    {
      title: (
        <Tooltip title="Points this rule contributes when it fires. Scores are additive and per-rule, so a rule firing several times still contributes once.">
          Score
        </Tooltip>
      ),
      dataIndex: "score",
      width: 80,
      align: "right",
      render: (score: number) => <span className="numeric-cell">+{score}</span>,
    },
    {
      title: "Triggers when",
      dataIndex: "threshold_summary",
      render: (summary: string) => <span className="text-sm">{summary}</span>,
    },
    {
      title: "Typology",
      dataIndex: "typology",
      width: 160,
      render: (typology: string) => <Tag style={{ margin: 0 }}>{humanise(typology)}</Tag>,
    },
  ];

  return (
    <div className="flex flex-col gap-4">
      <Alert
        type="success"
        showIcon
        message="These are the thresholds in force right now"
        description={`Generated from the running engine's configuration, not a maintained document. Every limit is an environment variable, so following a ${catalogue.regulator} circular is a configuration change rather than a code deploy.`}
      />

      <Row gutter={[16, 16]}>
        <Col xs={24} sm={12} lg={6}>
          <Card>
            <Statistic title="Rules" value={catalogue.rule_count} />
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card>
            <Statistic title="Jurisdiction" value={catalogue.jurisdiction} valueStyle={{ fontSize: 20 }} />
            <div className="mt-1 text-xs text-slate">{catalogue.regulator}</div>
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card>
            <Statistic title="Currency" value={catalogue.currency} valueStyle={{ fontSize: 20 }} />
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card>
            <Statistic
              title="Narrates from"
              value={catalogue.narrate_from_level.toUpperCase()}
              valueStyle={{ fontSize: 20 }}
            />
            <div className="mt-1 text-xs text-slate">Lower alerts never reach a model</div>
          </Card>
        </Col>
      </Row>

      <Card title="Risk bands">
        <Space wrap size="large">
          <Space>
            <RiskBadge level="low" />
            <span className="text-sm text-slate">0 – {bands.medium_from - 1}</span>
          </Space>
          <Space>
            <RiskBadge level="medium" />
            <span className="text-sm text-slate">
              {bands.medium_from} – {bands.high_from - 1}
            </span>
          </Space>
          <Space>
            <RiskBadge level="high" />
            <span className="text-sm text-slate">
              {bands.high_from} – {bands.critical_from - 1}
            </span>
          </Space>
          <Space>
            <RiskBadge level="critical" />
            <span className="text-sm text-slate">
              {bands.critical_from} – {bands.score_cap}
            </span>
          </Space>
        </Space>
        <div className="mt-3 text-xs text-slate">
          Scores are a plain sum of the rules that fired, capped at {bands.score_cap}. Additive
          rather than a fitted model, so a score can be explained as named contributions — &ldquo;85
          because structuring contributed 45 and jurisdiction exposure 40&rdquo; — which is a
          sentence that can be read aloud in a regulatory meeting.
        </div>
      </Card>

      <Card title="Rule catalogue">
        <Table<RuleDescriptor>
          rowKey="rule_id"
          dataSource={[...catalogue.rules]}
          columns={columns}
          pagination={false}
          size="middle"
          scroll={{ x: 980 }}
          expandable={{
            expandedRowRender: (rule) => (
              <div className="flex flex-col gap-3 py-2">
                <div className="text-sm">{rule.description}</div>
                <Descriptions
                  size="small"
                  bordered
                  column={{ xs: 1, md: 2 }}
                  items={[
                    {
                      key: "regulation",
                      label: "Regulation reference",
                      span: 2,
                      children: rule.regulation_ref,
                    },
                    ...Object.entries(rule.parameters).map(([key, value]) => ({
                      key,
                      label: humanise(key),
                      children: <span className="numeric-cell text-xs">{value}</span>,
                    })),
                  ]}
                />
              </div>
            ),
          }}
        />
      </Card>
    </div>
  );
}
