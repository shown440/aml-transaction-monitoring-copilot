/**
 * The case file: the screen an analyst actually works in.
 *
 * Its layout encodes the architecture. The rule findings and their
 * evidence come **first**, because they are the decision and they are
 * reproducible. The narrative comes after, labelled with what produced
 * it, because it is a drafting aid — and if it is a template rather than
 * a model draft, or the model's draft was rejected for citing a figure
 * that does not exist, the analyst must see that before they read a word
 * of it.
 *
 * The replay button is the determinism claim made usable: it re-runs the
 * engine over the stored transactions at the original reference time and
 * compares evidence hashes.
 */

import {
  CheckCircleOutlined,
  FileTextOutlined,
  ReloadOutlined,
  SafetyOutlined,
  UserAddOutlined,
} from "@ant-design/icons";
import {
  Alert,
  App,
  Badge,
  Button,
  Card,
  Col,
  Collapse,
  Descriptions,
  Divider,
  Form,
  Input,
  Modal,
  Row,
  Select,
  Space,
  Statistic,
  Table,
  Tag,
  Tooltip,
  Typography,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import { useState, type ReactNode } from "react";
import { useParams } from "react-router-dom";

import {
  useAlertDetail,
  useAlertTransactions,
  useAssignAlert,
  useChangeAlertStatus,
  useGenerateNarrative,
  useRecordDisposition,
  useVerifyReplay,
} from "@/features/alerts/api/alerts.queries";
import { EvidenceTable } from "@/features/alerts/components/EvidenceTable";
import { CaseFilePanel } from "@/features/casework/components/CaseFilePanel";
import { useAuth } from "@/features/auth/AuthProvider";
import { useServiceMeta } from "@/shared/api/meta.queries";
import {
  NarrativeSourceBadge,
  ObligationBadges,
  RiskBadge,
  StatusBadge,
} from "@/shared/components/RiskBadge";
import { ErrorState, NotFoundState, PanelSkeleton } from "@/shared/components/states";
import type {
  AlertStatus,
  DispositionOutcome,
  Narrative,
  Transaction,
} from "@/shared/types/domain";
import {
  formatCount,
  formatDateTime,
  formatDuration,
  humanise,
  truncateHash,
} from "@/shared/utils/format";
import { formatDecimalString } from "@/shared/utils/money";

interface DispositionFormValues {
  readonly outcome: DispositionOutcome;
  readonly rationale: string;
  readonly nextStatus: AlertStatus;
}

export function AlertDetailPage(): ReactNode {
  const { alertId } = useParams<{ alertId: string }>();
  const { message } = App.useApp();
  const { user } = useAuth();
  const { data: meta } = useServiceMeta();

  const [isDispositionOpen, setIsDispositionOpen] = useState(false);
  const [showTransactions, setShowTransactions] = useState(false);
  const [dispositionForm] = Form.useForm<DispositionFormValues>();

  const query = useAlertDetail(alertId);
  const transactions = useAlertTransactions(alertId, showTransactions);
  const changeStatus = useChangeAlertStatus();
  const recordDisposition = useRecordDisposition();
  const generateNarrative = useGenerateNarrative();
  const assign = useAssignAlert();
  const verifyReplay = useVerifyReplay();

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
  if (alertId === undefined) return <NotFoundState what="alert" />;

  const alert = query.data;
  const regulator = meta?.branding.regulator_name ?? "the regulator";
  const scoreCap = meta?.risk_bands.score_cap ?? 100;
  // Newest first from the API, so the first entry is the current draft.
  const latestNarrative: Narrative | undefined = alert.narratives[0];

  const handleStatusChange = async (nextStatus: AlertStatus): Promise<void> => {
    try {
      await changeStatus.mutateAsync({ alertId, nextStatus });
      message.success(`Case moved to ${humanise(nextStatus)}.`);
    } catch (error) {
      message.error(error instanceof Error ? error.message : "Could not change the status.");
    }
  };

  const handleDisposition = async (values: DispositionFormValues): Promise<void> => {
    try {
      await recordDisposition.mutateAsync({
        alertId,
        outcome: values.outcome,
        rationale: values.rationale,
        nextStatus: values.nextStatus,
      });
      message.success("Disposition recorded.");
      setIsDispositionOpen(false);
      dispositionForm.resetFields();
    } catch (error) {
      message.error(error instanceof Error ? error.message : "Could not record the disposition.");
    }
  };

  const handleNarrative = async (force: boolean): Promise<void> => {
    try {
      const narrative = await generateNarrative.mutateAsync({ alertId, force });
      if (narrative.status === "guardrail_rejected") {
        // Surfaced loudly: the model invented a figure, and the analyst
        // is now reading a template instead.
        message.warning(
          "The model cited a figure absent from the evidence, so its draft was rejected. A template narrative is shown instead.",
        );
      } else if (narrative.status === "fallback") {
        message.info("The model was unavailable. A narrative was built from the rule evidence.");
      } else {
        message.success("Narrative drafted.");
      }
    } catch (error) {
      message.error(error instanceof Error ? error.message : "Could not draft a narrative.");
    }
  };

  const handleReplay = async (): Promise<void> => {
    try {
      const result = await verifyReplay.mutateAsync(alertId);
      Modal[result.reproducible ? "success" : "warning"]({
        title: result.reproducible ? "Verdict reproduced" : "Replay diverged",
        width: 620,
        content: (
          <div className="flex flex-col gap-2 pt-2">
            <Typography.Paragraph>{result.message}</Typography.Paragraph>
            <Descriptions
              size="small"
              column={1}
              bordered
              items={[
                {
                  key: "stored",
                  label: "Stored evidence hash",
                  children: (
                    <span className="font-mono text-xs">
                      {truncateHash(result.stored_evidence_hash, 12)}
                    </span>
                  ),
                },
                {
                  key: "replayed",
                  label: "Replayed evidence hash",
                  children: (
                    <span className="font-mono text-xs">
                      {truncateHash(result.replayed_evidence_hash, 12)}
                    </span>
                  ),
                },
                {
                  key: "scope",
                  label: "Transactions replayed",
                  children: formatCount(result.transactions_replayed),
                },
                {
                  key: "asof",
                  label: "Screened as of",
                  children: formatDateTime(result.as_of),
                },
              ]}
            />
          </div>
        ),
      });
    } catch (error) {
      message.error(error instanceof Error ? error.message : "Could not replay this alert.");
    }
  };

  const transactionColumns: ColumnsType<Transaction> = [
    {
      title: "Transaction",
      dataIndex: "txn_id",
      width: 150,
      render: (id: string) => <span className="font-mono text-xs">{id}</span>,
    },
    {
      title: "When",
      dataIndex: "occurred_at",
      width: 170,
      render: (iso: string) => <span className="text-xs">{formatDateTime(iso)}</span>,
    },
    {
      title: "Amount",
      dataIndex: "amount",
      width: 150,
      align: "right",
      // Sorted on integer paisa, never the decimal string: comparing
      // "950000.00" to "1000000.00" as text puts them in the wrong order.
      sorter: (left, right) => left.amount_minor - right.amount_minor,
      render: (amount: string) => (
        <span className="numeric-cell">{formatDecimalString(amount)}</span>
      ),
    },
    {
      title: "Type",
      dataIndex: "txn_type",
      width: 140,
      render: (type: string) => <Tag style={{ margin: 0 }}>{humanise(type)}</Tag>,
    },
    {
      title: "Channel",
      dataIndex: "channel",
      width: 100,
      render: (channel: string) => humanise(channel),
    },
    { title: "Country", dataIndex: "counterparty_country", width: 90 },
    { title: "Branch", dataIndex: "branch_code", width: 90 },
  ];

  return (
    <div className="flex flex-col gap-4">
      {/* ── Header ── */}
      <Card>
        <Row gutter={[16, 16]} align="middle">
          <Col xs={24} lg={14}>
            <Space direction="vertical" size={4}>
              <Space size="small" wrap>
                <Typography.Title level={4} style={{ margin: 0 }} className="font-mono">
                  {alert.alert_id}
                </Typography.Title>
                <RiskBadge level={alert.risk_level} />
                <StatusBadge status={alert.status} />
                <ObligationBadges
                  requiresCtr={alert.requires_ctr}
                  requiresStr={alert.requires_str}
                  regulator={regulator}
                />
              </Space>
              <Typography.Text type="secondary">
                Account <span className="font-mono">{alert.account_no}</span> · customer{" "}
                <span className="font-mono">{alert.customer_id}</span> ·{" "}
                {formatCount(alert.txn_count)} transactions in scope
              </Typography.Text>
            </Space>
          </Col>

          <Col xs={24} lg={10}>
            <Space wrap className="lg:justify-end lg:flex">
              <Tooltip title="Re-run the engine over the stored transactions, at the original reference time, and compare evidence fingerprints.">
                <Button
                  icon={<SafetyOutlined />}
                  loading={verifyReplay.isPending}
                  onClick={() => {
                    void handleReplay();
                  }}
                >
                  Verify replay
                </Button>
              </Tooltip>

              {alert.assigned_to !== user?.user_id ? (
                <Button
                  icon={<UserAddOutlined />}
                  loading={assign.isPending}
                  onClick={() => {
                    void assign.mutateAsync({ alertId }).catch(() => {
                      message.error("Could not assign this case.");
                    });
                  }}
                >
                  Take case
                </Button>
              ) : (
                <Tag icon={<CheckCircleOutlined />} color="blue">
                  Assigned to you
                </Tag>
              )}

              {/* Only transitions this role may actually perform. The API
                  enforces the same list, so the UI never offers an action
                  that would come back as a 403. */}
              {alert.allowed_transitions.length > 0 ? (
                <Select<AlertStatus>
                  placeholder="Move case to…"
                  style={{ minWidth: 190 }}
                  loading={changeStatus.isPending}
                  value={null}
                  options={alert.allowed_transitions.map((status) => ({
                    value: status,
                    label: humanise(status),
                  }))}
                  onChange={(value) => {
                    void handleStatusChange(value);
                  }}
                />
              ) : (
                <Tag>Case closed</Tag>
              )}

              <Button
                type="primary"
                onClick={() => {
                  setIsDispositionOpen(true);
                }}
                disabled={alert.allowed_transitions.length === 0}
              >
                Record disposition
              </Button>
            </Space>
          </Col>
        </Row>
      </Card>

      <Row gutter={[16, 16]}>
        {/* ── Rule findings: the decision ── */}
        <Col xs={24} xl={14}>
          <Card
            title={
              <Space>
                <span>Rule findings</span>
                <Badge count={alert.rule_hits.length} />
                <Tooltip title="Produced by the deterministic rule engine. No model is involved in any of this, and re-screening the same transactions reproduces it exactly.">
                  <Tag color="blue" style={{ margin: 0 }}>
                    deterministic
                  </Tag>
                </Tooltip>
              </Space>
            }
            extra={
              <Tooltip title="SHA-256 over the rule hits. Identical input yields an identical hash.">
                <span className="font-mono text-xs text-slate">
                  {truncateHash(alert.evidence_hash)}
                </span>
              </Tooltip>
            }
          >
            <Row gutter={16} className="mb-4">
              <Col span={8}>
                <Statistic
                  title="Score"
                  value={alert.total_score}
                  suffix={`/ ${String(scoreCap)}`}
                />
              </Col>
              <Col span={8}>
                <Statistic title="Rules fired" value={alert.rule_hits.length} />
              </Col>
              <Col span={8}>
                <Statistic
                  title="Screened as of"
                  value={formatDateTime(alert.as_of)}
                  valueStyle={{ fontSize: 14 }}
                />
              </Col>
            </Row>

            <Collapse
              accordion={false}
              defaultActiveKey={alert.rule_hits.map((hit) => hit.rule_id)}
              items={alert.rule_hits.map((hit) => ({
                key: hit.rule_id,
                label: (
                  <Space wrap>
                    <Tag className="font-mono" style={{ margin: 0 }}>
                      {hit.rule_id}
                    </Tag>
                    <span className="font-medium">{hit.rule_name}</span>
                    <RiskBadge level={hit.severity} />
                    <Tag style={{ margin: 0 }}>+{hit.score}</Tag>
                  </Space>
                ),
                children: (
                  <div className="flex flex-col gap-3">
                    {/* The citation that lets an auditor walk from this
                        alert back to the clause justifying it. */}
                    <Typography.Text type="secondary" className="text-xs">
                      Regulation: {hit.regulation_ref} · typology {humanise(hit.typology)}
                    </Typography.Text>
                    <EvidenceTable evidence={hit.evidence} />
                  </div>
                ),
              }))}
            />
          </Card>
        </Col>

        {/* ── Narrative: the drafting aid ── */}
        <Col xs={24} xl={10}>
          <Card
            title={
              <Space>
                <FileTextOutlined />
                <span>STR narrative</span>
                {latestNarrative !== undefined ? (
                  <NarrativeSourceBadge
                    status={latestNarrative.status}
                    modelUsed={latestNarrative.model_used}
                  />
                ) : null}
              </Space>
            }
            extra={
              <Space>
                <Button
                  size="small"
                  icon={<ReloadOutlined />}
                  loading={generateNarrative.isPending}
                  onClick={() => {
                    void handleNarrative(latestNarrative !== undefined);
                  }}
                >
                  {latestNarrative === undefined ? "Draft" : "Redraft"}
                </Button>
              </Space>
            }
          >
            {latestNarrative === undefined ? (
              <Alert
                type="info"
                showIcon
                message="No narrative yet"
                description="The rule findings on the left are complete and actionable without one. Drafting a narrative only turns them into prose for the case file."
              />
            ) : (
              <div className="flex flex-col gap-3">
                {latestNarrative.guardrail_notes.length > 0 ? (
                  <Alert
                    type="error"
                    showIcon
                    message="The model's draft was rejected"
                    description={
                      <ul className="mb-0 pl-4 text-xs">
                        {latestNarrative.guardrail_notes.map((note, index) => (
                          <li key={index}>{note}</li>
                        ))}
                      </ul>
                    }
                  />
                ) : null}

                <Descriptions
                  size="small"
                  column={2}
                  items={[
                    {
                      key: "typology",
                      label: "Typology",
                      children: humanise(latestNarrative.typology),
                    },
                    {
                      key: "confidence",
                      label: "Confidence",
                      children: `${String(Math.round(latestNarrative.typology_confidence * 100))}%`,
                    },
                    {
                      key: "model",
                      label: "Produced by",
                      children: (
                        <span className="font-mono text-xs">{latestNarrative.model_used}</span>
                      ),
                    },
                    {
                      key: "elapsed",
                      label: "Took",
                      children: formatDuration(latestNarrative.generation_ms),
                    },
                  ]}
                />

                <Divider orientation="left" plain style={{ margin: "4px 0" }}>
                  Draft for {regulator}
                </Divider>
                <Typography.Paragraph className="narrative-text whitespace-pre-wrap">
                  {latestNarrative.str_draft_en}
                </Typography.Paragraph>

                {latestNarrative.summary_bn !== "" ? (
                  <>
                    <Divider orientation="left" plain style={{ margin: "4px 0" }}>
                      বাংলা সারসংক্ষেপ
                    </Divider>
                    <Typography.Paragraph className="narrative-text whitespace-pre-wrap">
                      {latestNarrative.summary_bn}
                    </Typography.Paragraph>
                  </>
                ) : null}

                {latestNarrative.recommended_actions.length > 0 ? (
                  <>
                    <Divider orientation="left" plain style={{ margin: "4px 0" }}>
                      Next steps
                    </Divider>
                    <ol className="mb-0 pl-5 text-sm">
                      {latestNarrative.recommended_actions.map((action, index) => (
                        <li key={index}>{action}</li>
                      ))}
                    </ol>
                  </>
                ) : null}
              </div>
            )}
          </Card>
        </Col>
      </Row>

      {/* ── Transactions, loaded on demand ── */}
      <Card
        title="Transactions in scope"
        extra={
          <Button
            onClick={() => {
              setShowTransactions((value) => !value);
            }}
          >
            {showTransactions ? "Hide" : `Show ${formatCount(alert.txn_count)}`}
          </Button>
        }
      >
        {!showTransactions ? (
          <Typography.Text type="secondary">
            Loaded on demand — an alert can span hundreds of transactions, and the rule evidence
            above already names the ones that triggered it.
          </Typography.Text>
        ) : transactions.isPending ? (
          <PanelSkeleton />
        ) : transactions.isError ? (
          <ErrorState
            error={transactions.error}
            onRetry={() => {
              void transactions.refetch();
            }}
          />
        ) : (
          <Table<Transaction>
            rowKey="txn_id"
            dataSource={[...transactions.data.items]}
            columns={transactionColumns}
            size="small"
            pagination={{ pageSize: 20, showSizeChanger: false }}
            scroll={{ x: 900 }}
          />
        )}
      </Card>

      {/* ── Disposition history ── */}
      {alert.dispositions.length > 0 ? (
        <Card title="Disposition history">
          <Space direction="vertical" size="middle" className="w-full">
            {alert.dispositions.map((disposition) => (
              <div key={disposition.id} className="border-l-2 border-hairline pl-3">
                <Space size="small" wrap>
                  <Tag
                    color={
                      disposition.outcome === "true_positive"
                        ? "red"
                        : disposition.outcome === "false_positive"
                          ? "green"
                          : "gold"
                    }
                    style={{ margin: 0 }}
                  >
                    {humanise(disposition.outcome)}
                  </Tag>
                  <Typography.Text type="secondary" className="text-xs">
                    {humanise(disposition.previous_status)} → {humanise(disposition.new_status)} ·{" "}
                    {formatDateTime(disposition.created_at)}
                  </Typography.Text>
                </Space>
                <Typography.Paragraph className="mb-0 mt-1 text-sm">
                  {disposition.rationale}
                </Typography.Paragraph>
              </div>
            ))}
          </Space>
        </Card>
      ) : null}

      {/* ── Case file ──
          After the dispositions on purpose: the verdict and its evidence
          are what the analyst reads first, and the human record is what
          they add once they have. */}
      <CaseFilePanel alertId={alertId} />

      {/* ── Disposition modal ── */}
      <Modal
        open={isDispositionOpen}
        title="Record disposition"
        okText="Record"
        confirmLoading={recordDisposition.isPending}
        onOk={() => {
          dispositionForm.submit();
        }}
        onCancel={() => {
          setIsDispositionOpen(false);
        }}
      >
        <Alert
          type="info"
          showIcon
          className="mb-4"
          message="The conclusion and the status change are recorded together, in one transaction, and written to the audit trail."
        />
        <Form<DispositionFormValues>
          form={dispositionForm}
          layout="vertical"
          requiredMark={false}
          onFinish={(values) => {
            void handleDisposition(values);
          }}
          scrollToFirstError
        >
          <Form.Item
            name="outcome"
            label="Conclusion"
            rules={[{ required: true, message: "Choose a conclusion." }]}
          >
            <Select
              placeholder="What did the review find?"
              options={[
                { value: "true_positive", label: "True positive — the concern is substantiated" },
                {
                  value: "false_positive",
                  label: "False positive — explained by legitimate activity",
                },
                { value: "needs_more_info", label: "Needs more information" },
              ]}
            />
          </Form.Item>

          <Form.Item
            name="nextStatus"
            label="Move case to"
            rules={[{ required: true, message: "Choose the next status." }]}
          >
            <Select
              placeholder="Next status"
              options={alert.allowed_transitions.map((status) => ({
                value: status,
                label: humanise(status),
              }))}
            />
          </Form.Item>

          <Form.Item
            name="rationale"
            label="Rationale"
            // The database enforces the same floor. "FP" is not a
            // rationale a regulator will accept three years later.
            rules={[
              { required: true, message: "A rationale is required." },
              { min: 10, message: "Give at least 10 characters — this is read in an audit." },
              { max: 4000, message: "Keep it under 4,000 characters." },
            ]}
            extra="Recorded permanently and attributed to you. Write what the next reader needs to understand the decision."
          >
            <Input.TextArea
              rows={5}
              placeholder="What was reviewed, what explained it, and why this conclusion follows."
            />
          </Form.Item>
        </Form>
      </Modal>
    </div>
  );
}
