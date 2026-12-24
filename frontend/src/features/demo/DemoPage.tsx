/**
 * Synthetic screening run.
 *
 * The screen that makes the engine's claims checkable in a browser:
 * generate a labelled portfolio, screen it, and see measured precision
 * and recall rather than asserted ones.
 *
 * It states its own limitation. Precision here is measured on data whose
 * patterns this project also wrote. The portfolio includes
 * boundary-adjacent *benign* accounts so the figure reflects selectivity
 * rather than the generator's politeness — but it describes internal
 * consistency, not real-world performance, and saying so is worth more
 * than a flattering number.
 */

import { ExperimentOutlined, ThunderboltOutlined } from "@ant-design/icons";
import {
  Alert,
  App,
  Button,
  Card,
  Col,
  Descriptions,
  Form,
  InputNumber,
  Progress,
  Row,
  Space,
  Statistic,
  Switch,
  Table,
  Tag,
  Typography,
} from "antd";
import { useMutation } from "@tanstack/react-query";
import { useQueryClient } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";

import { paths } from "@/shared/config/paths";
import { alertKeys } from "@/features/alerts/api/alerts.queries";
import { apiClient, newIdempotencyKey } from "@/shared/api/client";
import { RiskBadge } from "@/shared/components/RiskBadge";
import type { DemoRunResponse, ScreenedAlert } from "@/shared/types/domain";
import { formatCount, formatDuration, formatPercent } from "@/shared/utils/format";

interface DemoFormValues {
  readonly customers: number;
  readonly suspiciousAccounts: number;
  readonly persist: boolean;
  readonly narrate: boolean;
}

export function DemoPage(): ReactNode {
  const { message } = App.useApp();
  const queryClient = useQueryClient();
  const [result, setResult] = useState<DemoRunResponse | null>(null);
  const [wasPersisted, setWasPersisted] = useState(false);

  const run = useMutation({
    mutationFn: (values: DemoFormValues) =>
      apiClient.post<DemoRunResponse>(
        "/demo",
        {
          customers: values.customers,
          suspicious_accounts: values.suspiciousAccounts,
          persist: values.persist,
          narrate: values.narrate,
        },
        // A retried run must not double-ingest and corrupt the metrics.
        { idempotencyKey: newIdempotencyKey() },
      ),
    onSuccess: async (response, values) => {
      setResult(response);
      setWasPersisted(values.persist);
      message.success(
        `Screened ${formatCount(response.result.transactions_screened)} transactions in ${formatDuration(response.result.rules_duration_ms)}.`,
      );
      if (values.persist) {
        // The queue and dashboard now have new rows behind them.
        await queryClient.invalidateQueries({ queryKey: alertKeys.all });
      }
    },
    onError: (error: Error) => {
      message.error(error.message);
    },
  });

  const metrics = result?.metrics ?? null;
  const screening = result?.result ?? null;

  return (
    <div className="flex flex-col gap-4">
      <Alert
        type="warning"
        showIcon
        message="Synthetic data, generated here"
        description="Fabricated from a fixed seed and a fixed time anchor, so the same settings reproduce the same portfolio every time. Nothing here derives from a real customer or transaction."
      />

      <Row gutter={[16, 16]}>
        <Col xs={24} lg={9}>
          <Card title="Run a screening">
            <Form<DemoFormValues>
              layout="vertical"
              requiredMark={false}
              initialValues={{
                customers: 200,
                suspiciousAccounts: 25,
                persist: false,
                narrate: false,
              }}
              onFinish={(values) => {
                run.mutate(values);
              }}
              disabled={run.isPending}
            >
              <Form.Item
                name="customers"
                label="Customers"
                rules={[{ required: true, message: "How many customers?" }]}
                extra="Each gets 10–20 benign transactions sized against a declared income."
              >
                <InputNumber min={10} max={5000} step={50} className="w-full" />
              </Form.Item>

              <Form.Item
                name="suspiciousAccounts"
                label="Accounts with a planted typology"
                rules={[{ required: true, message: "How many planted patterns?" }]}
                extra="Applied round-robin across all six typologies, so each is represented. Half as many boundary-adjacent benign accounts are added too — they are what make the precision figure meaningful."
              >
                <InputNumber min={0} max={500} step={5} className="w-full" />
              </Form.Item>

              <Form.Item
                name="persist"
                label="Store the alerts"
                valuePropName="checked"
                extra="Writes to the database so the alerts appear in the queue. Re-running with the same settings is idempotent — alert ids derive from the evidence, so nothing duplicates."
              >
                <Switch />
              </Form.Item>

              <Form.Item
                name="narrate"
                label="Draft narratives"
                valuePropName="checked"
                extra="Only alerts at HIGH or above reach the model. Slow on a local model, and leaving it off still produces every alert and all of its evidence."
              >
                <Switch />
              </Form.Item>

              <Button
                type="primary"
                htmlType="submit"
                icon={<ThunderboltOutlined />}
                loading={run.isPending}
                block
                size="large"
              >
                Generate and screen
              </Button>
            </Form>
          </Card>
        </Col>

        <Col xs={24} lg={15}>
          {screening === null ? (
            <Card className="flex min-h-[280px] items-center justify-center">
              <Space direction="vertical" align="center">
                <ExperimentOutlined style={{ fontSize: 40, color: "var(--text-slate)" }} />
                <Typography.Text type="secondary">
                  Run a screening to see measured throughput and detection quality.
                </Typography.Text>
              </Space>
            </Card>
          ) : (
            <div className="flex flex-col gap-4">
              <Card title="Throughput">
                <Row gutter={[16, 16]}>
                  <Col xs={12} md={6}>
                    <Statistic
                      title="Transactions"
                      value={screening.transactions_screened}
                      formatter={(value) => formatCount(Number(value))}
                    />
                  </Col>
                  <Col xs={12} md={6}>
                    <Statistic title="Alerts" value={screening.alerts_raised} />
                  </Col>
                  <Col xs={12} md={6}>
                    <Statistic
                      title="Rule engine"
                      value={formatDuration(screening.rules_duration_ms)}
                      valueStyle={{ fontSize: 20 }}
                    />
                  </Col>
                  <Col xs={12} md={6}>
                    <Statistic
                      title="Throughput"
                      value={
                        screening.rules_duration_ms > 0
                          ? Math.round(
                              screening.transactions_screened /
                                (screening.rules_duration_ms / 1000),
                            )
                          : 0
                      }
                      suffix="txn/s"
                      formatter={(value) => formatCount(Number(value))}
                      valueStyle={{ fontSize: 20 }}
                    />
                  </Col>
                </Row>

                <Alert
                  type="success"
                  showIcon
                  className="mt-4"
                  message={`${formatCount(screening.llm_calls_avoided)} transactions never reached a model`}
                  description={`One model call per transaction would have been ${formatCount(screening.transactions_screened)}. This run made ${formatCount(screening.llm_calls_made)} — the rule engine decides, and only serious alerts are worth drafting prose for.`}
                />
              </Card>

              {metrics !== null ? (
                <Card title="Detection vs planted ground truth">
                  <Row gutter={[16, 16]}>
                    <Col xs={24} md={8}>
                      <Statistic title="Recall" value={formatPercent(metrics.recall)} />
                      <Progress percent={Math.round(metrics.recall * 100)} size="small" showInfo={false} />
                      <div className="text-xs text-slate">
                        {formatCount(metrics.true_positives)} of{" "}
                        {formatCount(metrics.injected_suspicious)} planted patterns detected
                      </div>
                    </Col>
                    <Col xs={24} md={8}>
                      <Statistic title="Precision" value={formatPercent(metrics.precision)} />
                      <Progress
                        percent={Math.round(metrics.precision * 100)}
                        size="small"
                        showInfo={false}
                        status={metrics.precision < 0.7 ? "exception" : "normal"}
                      />
                      <div className="text-xs text-slate">
                        {formatCount(metrics.false_positives)} false positives
                      </div>
                    </Col>
                    <Col xs={24} md={8}>
                      <Statistic title="F1" value={formatPercent(metrics.f1)} />
                      <div className="mt-2 text-xs text-slate">
                        {formatCount(metrics.false_negatives)} missed
                      </div>
                    </Col>
                  </Row>

                  <Alert
                    type="info"
                    showIcon
                    className="mt-4"
                    message="What these numbers do and do not mean"
                    description="Measured against patterns this project planted itself, in data it also generated. The portfolio includes benign accounts placed just outside every threshold, so precision reflects the engine's selectivity rather than the generator being polite — but this is a statement about internal consistency, not about real-world performance on a bank's book."
                  />

                  <Descriptions
                    className="mt-4"
                    size="small"
                    bordered
                    column={{ xs: 1, md: 3 }}
                    items={Object.entries(metrics.per_rule_hits).map(([ruleId, count]) => ({
                      key: ruleId,
                      label: ruleId,
                      children: `${formatCount(count)} alerts`,
                    }))}
                  />
                </Card>
              ) : null}

              <Card
                title="Top alerts"
                extra={
                  <Link to={paths.alerts} className="text-sm">
                    Open the queue
                  </Link>
                }
              >
                <Table<ScreenedAlert>
                  rowKey="alert_id"
                  dataSource={[...screening.alerts].slice(0, 10)}
                  pagination={false}
                  size="small"
                  columns={[
                    {
                      title: "Alert",
                      dataIndex: "alert_id",
                      // Linkable only when the run was persisted — an
                      // unpersisted alert has no page to open.
                      render: (alertId: string) =>
                        wasPersisted ? (
                          <Link to={paths.alertDetail(alertId)} className="font-mono text-xs">
                            {alertId}
                          </Link>
                        ) : (
                          <span className="font-mono text-xs">{alertId}</span>
                        ),
                    },
                    { title: "Account", dataIndex: "account_no", render: (value: string) => <span className="font-mono text-xs">{value}</span> },
                    {
                      title: "Risk",
                      dataIndex: "risk_level",
                      render: (_value, row) => <RiskBadge level={row.risk_level} score={row.total_score} />,
                    },
                    {
                      title: "Rules",
                      dataIndex: "rule_ids",
                      render: (ruleIds: readonly string[]) => (
                        <Space size={2} wrap>
                          {ruleIds.map((id) => (
                            <Tag key={id} style={{ margin: 0 }}>
                              {id}
                            </Tag>
                          ))}
                        </Space>
                      ),
                    },
                  ]}
                />
              </Card>

              <Card title="Generator" size="small">
                <Descriptions
                  size="small"
                  column={{ xs: 1, md: 3 }}
                  items={[
                    { key: "seed", label: "Seed", children: result?.generator.seed },
                    { key: "anchor", label: "Time anchor", children: result?.generator.as_of.slice(0, 10) },
                    { key: "planted", label: "Planted", children: result?.generator.planted_typologies },
                    { key: "nearmiss", label: "Near-miss accounts", children: result?.generator.near_miss_accounts },
                  ]}
                />
                <Typography.Text type="secondary" className="text-xs">
                  {result?.disclaimer}
                </Typography.Text>
              </Card>
            </div>
          )}
        </Col>
      </Row>
    </div>
  );
}
