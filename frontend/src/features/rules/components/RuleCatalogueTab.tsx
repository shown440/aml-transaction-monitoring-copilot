/**
 * What the engine is enforcing right now.
 *
 * Generated server-side from the rules in force, not from a maintained
 * document: a published threshold that differs from the enforced one is
 * exactly the discrepancy an examiner looks for.
 *
 * Open to every role on purpose. An analyst reading an alert needs the
 * rule that raised it, and an alert whose rule cannot be looked up is an
 * alert nobody can explain.
 */

import {
  Alert,
  Button,
  Card,
  Col,
  Descriptions,
  Grid,
  Row,
  Space,
  Statistic,
  Table,
  Tag,
  Tooltip,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import type { ReactNode } from "react";

import { RiskBadge } from "@/shared/components/RiskBadge";
import { RoleGuard } from "@/shared/components/RoleGuard";
import { ErrorState, PanelSkeleton } from "@/shared/components/states";
import { useRuleCatalogue } from "@/shared/api/meta.queries";
import { rolesAtLeast, type RuleDescriptor } from "@/shared/types/domain";
import { humanise } from "@/shared/utils/format";

interface RuleCatalogueTabProps {
  /**
   * Switches the page to the Definitions tab.
   *
   * The authoring controls live one tab away, which an administrator
   * landing here has no way to know. A control nobody can find is, from
   * where the user stands, a control that does not exist — so the tab
   * that everyone lands on carries the way in.
   */
  readonly onAdminister: () => void;
}

export function RuleCatalogueTab({ onAdminister }: RuleCatalogueTabProps): ReactNode {
  // Resolved here rather than handed to antd as a responsive object: a field
  // below declares a full-width span, and that span has to agree with the
  // column count or antd clamps it and logs "Sum of column `span` in a line
  // not match `column`" — which is what a one-column phone layout does to a
  // field asking for two.
  const screens = Grid.useBreakpoint();
  const detailColumns = screens.md === true ? 2 : 1;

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
        description={`Generated from the rules the engine is actually running, not a maintained document. Every limit is a stored, versioned parameter, so following a ${catalogue.regulator} circular is a change made on the Definitions tab rather than a code deploy.`}
        action={
          <RoleGuard allowedRoles={rolesAtLeast("admin")} fallback={null}>
            <Button size="small" type="primary" onClick={onAdminister}>
              Retune these rules
            </Button>
          </RoleGuard>
        }
      />

      <Row gutter={[16, 16]}>
        <Col xs={24} sm={12} lg={6}>
          <Card>
            <Statistic title="Rules" value={catalogue.rule_count} />
          </Card>
        </Col>
        <Col xs={24} sm={12} lg={6}>
          <Card>
            <Statistic
              title="Jurisdiction"
              value={catalogue.jurisdiction}
              valueStyle={{ fontSize: 20 }}
            />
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
                  column={detailColumns}
                  items={[
                    {
                      key: "regulation",
                      label: "Regulation reference",
                      span: detailColumns,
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
