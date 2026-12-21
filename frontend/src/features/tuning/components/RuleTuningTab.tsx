/**
 * Threshold tuning: how each rule is performing, and what follows from it.
 *
 * The table is the point, not the recommendations. A reviewer's first
 * question about a detection rule is "how often is it right?", and until
 * this screen existed the answer lived in the dispositions table where
 * nobody could see it. Every row therefore shows its counts even when it
 * supports no proposal at all — a rule with 4 verdicts and a rule with
 * 400 should never look alike.
 *
 * Why the proposals are behind an expander
 * ----------------------------------------
 * A proposal without its denominator invites somebody to act on a
 * threshold derived from three alerts. Expanding a row shows the figures
 * and the proposal together, and the apply button lives there rather than
 * in the row, so it cannot be clicked from a view that does not show what
 * it rests on.
 *
 * What the buttons do *not* do
 * ---------------------------
 * Apply does not change a rule here. It posts the stored proposal to the
 * tuning endpoint, which hands it to rule administration — so a
 * detection-reducing change still waits for a second person, and the
 * response says which happened rather than assuming.
 */

import {
  App,
  Alert,
  Button,
  Form,
  Input,
  Modal,
  Space,
  Table,
  Tag,
  Tooltip,
  Typography,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import { useState } from "react";
import type { ReactNode } from "react";

import { useAuth } from "@/features/auth/AuthProvider";
import {
  useApplyRecommendation,
  useDismissRecommendation,
  useGenerateRecommendations,
  useTuningReview,
} from "@/features/tuning/api/tuning.queries";
import { ProposalPanel } from "@/features/tuning/components/ProposalPanel";
import { formatPrecision } from "@/features/tuning/components/tuning-presentation";
import {
  TUNING_REASON_MAX_LENGTH,
  TUNING_REASON_MIN_LENGTH,
} from "@/features/tuning/constants/api-endpoints";
import { RoleGuard } from "@/shared/components/RoleGuard";
import { ErrorState, TableSkeleton } from "@/shared/components/states";
import { rolesAtLeast, type RuleTuningReview } from "@/shared/types/domain";
import { validatedValues } from "@/shared/utils/forms";

type Decision = "apply" | "dismiss";

interface PendingDecision {
  readonly recommendationId: string;
  readonly kind: Decision;
}

interface ReasonForm {
  readonly reason: string;
}

export function RuleTuningTab(): ReactNode {
  const { message } = App.useApp();
  const { can } = useAuth();
  const review = useTuningReview();
  const generate = useGenerateRecommendations();
  const apply = useApplyRecommendation();
  const dismiss = useDismissRecommendation();
  const [pending, setPending] = useState<PendingDecision | null>(null);
  const [form] = Form.useForm<ReasonForm>();

  if (review.isPending) return <TableSkeleton rows={6} />;
  if (review.isError) {
    return (
      <ErrorState
        error={review.error}
        onRetry={() => {
          void review.refetch();
        }}
      />
    );
  }

  const rules = review.data.rules;
  const withProposals = rules.filter((rule) => rule.proposals.length > 0);

  const handleGenerate = async (): Promise<void> => {
    try {
      const result = await generate.mutateAsync();
      message.success(
        result.created === 0
          ? "Nothing to recommend: the dispositions do not support a change."
          : `${String(result.created)} recommendation${result.created === 1 ? "" : "s"} stored.`,
      );
    } catch (error) {
      message.error(error instanceof Error ? error.message : "Could not generate recommendations.");
    }
  };

  const handleDecision = async (): Promise<void> => {
    if (pending === null) return;
    const values = await validatedValues(form);
    if (values === null) return;

    try {
      if (pending.kind === "apply") {
        const result = await apply.mutateAsync({
          recommendationId: pending.recommendationId,
          reason: values.reason,
        });
        // The response, not an assumption: a loosening is staged.
        message[result.staged_for_approval ? "warning" : "success"](result.detail);
      } else {
        await dismiss.mutateAsync({
          recommendationId: pending.recommendationId,
          reason: values.reason,
        });
        message.success("Recommendation dismissed; the reason is on the audit trail.");
      }
      setPending(null);
      form.resetFields();
    } catch (error) {
      message.error(error instanceof Error ? error.message : "The decision could not be recorded.");
    }
  };

  const columns: ColumnsType<RuleTuningReview> = [
    {
      title: "Rule",
      dataIndex: "rule_id",
      width: 90,
      render: (ruleId: string) => <span className="font-mono font-semibold">{ruleId}</span>,
    },
    { title: "Name", dataIndex: "rule_name", ellipsis: true },
    {
      title: "Alerts",
      dataIndex: "alerts",
      width: 90,
      align: "right",
    },
    {
      title: "Judged",
      dataIndex: "dispositioned",
      width: 90,
      align: "right",
      render: (count: number, rule) => (
        <Tooltip
          title={`${String(rule.true_positives)} confirmed, ${String(rule.false_positives)} false, ${String(rule.needs_more_info)} undecided`}
        >
          <span>{count}</span>
        </Tooltip>
      ),
    },
    {
      title: "Precision",
      dataIndex: "precision",
      width: 120,
      align: "right",
      render: (precision: string | null, rule) => (
        <Space size={6}>
          <span className={rule.is_noisy ? "font-semibold text-amber-600" : undefined}>
            {formatPrecision(precision)}
          </span>
          {rule.is_noisy ? (
            <Tooltip title="At or below the configured precision floor. Reported, not acted on.">
              <Tag color="warning" style={{ margin: 0 }}>
                noisy
              </Tag>
            </Tooltip>
          ) : null}
        </Space>
      ),
    },
    {
      title: "Proposal",
      key: "proposal",
      width: 150,
      render: (_: unknown, rule) =>
        rule.proposals.length === 0 ? (
          <span className="text-slate-400">none</span>
        ) : (
          <Tag color={rule.open_recommendation_id === null ? "processing" : "success"}>
            {rule.proposals.length} parameter{rule.proposals.length === 1 ? "" : "s"}
          </Tag>
        ),
    },
  ];

  return (
    <Space direction="vertical" size="middle" className="w-full">
      <Alert
        type="info"
        showIcon
        message="These are recommendations, not changes"
        description={
          `Figures come from the dispositions analysts recorded in the last ${String(review.data.window_days)} days. ` +
          "A proposal never excludes an alert an analyst confirmed as a true positive, and applying " +
          "one goes through rule administration — so a change that reduces detection still waits " +
          "for a second person to approve it."
        }
      />

      <div className="flex items-center justify-between gap-3">
        <Typography.Text type="secondary">
          {withProposals.length === 0
            ? "No rule currently has evidence supporting a threshold change."
            : `${String(withProposals.length)} rule${withProposals.length === 1 ? "" : "s"} with a supported proposal.`}
        </Typography.Text>
        <RoleGuard allowedRoles={rolesAtLeast("admin")} fallback={null}>
          <Button
            type="primary"
            loading={generate.isPending}
            onClick={() => {
              void handleGenerate();
            }}
          >
            Generate recommendations
          </Button>
        </RoleGuard>
      </div>

      <Table<RuleTuningReview>
        rowKey="rule_id"
        dataSource={[...rules]}
        columns={columns}
        pagination={false}
        size="small"
        expandable={{
          expandedRowRender: (rule) => (
            <ProposalPanel
              review={rule}
              onApply={
                can("admin")
                  ? (recommendationId) => {
                      setPending({ recommendationId, kind: "apply" });
                    }
                  : undefined
              }
              onDismiss={
                can("compliance_officer")
                  ? (recommendationId) => {
                      setPending({ recommendationId, kind: "dismiss" });
                    }
                  : undefined
              }
            />
          ),
        }}
      />

      <Modal
        open={pending !== null}
        title={
          pending?.kind === "apply"
            ? "Apply through rule administration"
            : "Dismiss this recommendation"
        }
        okText={pending?.kind === "apply" ? "Apply" : "Dismiss"}
        confirmLoading={apply.isPending || dismiss.isPending}
        onOk={() => {
          void handleDecision();
        }}
        onCancel={() => {
          setPending(null);
          form.resetFields();
        }}
        destroyOnClose
      >
        <Alert
          type={pending?.kind === "apply" ? "warning" : "info"}
          showIcon
          className="mb-3"
          message={
            pending?.kind === "apply"
              ? "A change that reduces detection will be staged for a second person, not applied."
              : "Dismissing records that the team accepts this rule's noise."
          }
        />
        <Form form={form} layout="vertical" requiredMark>
          <Form.Item
            name="reason"
            label="Reason"
            rules={[
              { required: true, message: "A reason is required." },
              {
                min: TUNING_REASON_MIN_LENGTH,
                message: `At least ${String(TUNING_REASON_MIN_LENGTH)} characters.`,
              },
              { max: TUNING_REASON_MAX_LENGTH, message: "Too long." },
            ]}
          >
            <Input.TextArea
              rows={3}
              placeholder="What the dispositions showed, and why this is the right response."
            />
          </Form.Item>
        </Form>
      </Modal>
    </Space>
  );
}
