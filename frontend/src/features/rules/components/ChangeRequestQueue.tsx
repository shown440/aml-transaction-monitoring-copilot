/**
 * The maker-checker queue for rule changes.
 *
 * Only changes that *reduce* detection arrive here: disabling a rule, or
 * moving a parameter in the direction that produces fewer alerts. Those
 * are the acts that can stop filings being raised while leaving nothing
 * in any queue to reveal it, and an audit entry written afterwards names
 * who did it but not in time to prevent it.
 *
 * Approving is restricted to a compliance officer or above, and refused
 * for whoever requested the change — enforced by the service, and again
 * by a `CHECK` constraint, so it holds even against a direct SQL write.
 * The approve button is hidden for the requester as a courtesy; it was
 * never going to succeed.
 */

import { App, Button, Card, Empty, Form, Input, Modal, Space, Table, Tag, Tooltip } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useState } from "react";
import type { ReactNode } from "react";

import { useAuth } from "@/features/auth/AuthProvider";
import {
  useApproveChange,
  useChangeRequests,
  useRejectChange,
} from "@/features/rules/api/rules.queries";
import { CheckReportPanel } from "@/features/rules/components/CheckReportPanel";
import { reasonRules } from "@/features/rules/validators/rules.validators";
import { RoleGuard } from "@/shared/components/RoleGuard";
import { ErrorState, TableSkeleton } from "@/shared/components/states";
import { rolesAtLeast, type Loosening, type RuleChangeRequest } from "@/shared/types/domain";

type Decision = "approve" | "reject";

export function ChangeRequestQueue(): ReactNode {
  const { user } = useAuth();
  const query = useChangeRequests({ status: "pending" });
  const [decision, setDecision] = useState<{
    readonly request: RuleChangeRequest;
    readonly kind: Decision;
  } | null>(null);

  if (query.isPending) return <TableSkeleton rows={3} />;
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

  const requests = query.data.change_requests;

  const columns: ColumnsType<RuleChangeRequest> = [
    {
      title: "Rule",
      dataIndex: "rule_id",
      width: 90,
      render: (ruleId: string) => <span className="font-mono font-semibold">{ruleId}</span>,
    },
    {
      title: "Change",
      dataIndex: "kind",
      width: 110,
      render: (kind: RuleChangeRequest["kind"]) => (
        <Tag color={kind === "disable" ? "error" : "warning"} style={{ margin: 0 }}>
          {kind}
        </Tag>
      ),
    },
    {
      title: "What it loosens",
      dataIndex: "loosenings",
      render: (loosenings: readonly Loosening[]) => (
        <Space direction="vertical" size={0}>
          {loosenings.map((item) => (
            <span key={item.parameter} className="text-xs">
              <span className="font-medium">{item.label}</span>{" "}
              <span className="numeric-cell">{String(item.before)}</span> →{" "}
              <span className="numeric-cell">{String(item.after)}</span>
              <span className="ml-2 text-slate">{item.effect}</span>
            </span>
          ))}
        </Space>
      ),
    },
    {
      title: "Reason given",
      dataIndex: "request_reason",
      width: 220,
      render: (reason: string) => <span className="text-xs">{reason}</span>,
    },
    {
      title: "Requested",
      dataIndex: "created_at",
      width: 180,
      render: (at: string) => <span className="numeric-cell text-xs">{at}</span>,
    },
    {
      title: "",
      key: "actions",
      width: 170,
      render: (_value, row) => {
        const isRequester = user?.user_id === row.requested_by;
        return (
          <RoleGuard allowedRoles={rolesAtLeast("compliance_officer")} fallback={null}>
            {isRequester ? (
              <Tooltip title="You requested this change. A second person has to approve it — that is the whole point of the control, and the database refuses it too.">
                <Button size="small" disabled>
                  Awaiting someone else
                </Button>
              </Tooltip>
            ) : (
              <Space size="small">
                <Button
                  size="small"
                  type="primary"
                  onClick={() => {
                    setDecision({ request: row, kind: "approve" });
                  }}
                >
                  Approve
                </Button>
                <Button
                  size="small"
                  danger
                  onClick={() => {
                    setDecision({ request: row, kind: "reject" });
                  }}
                >
                  Reject
                </Button>
              </Space>
            )}
          </RoleGuard>
        );
      },
    },
  ];

  return (
    <Card
      title="Changes awaiting approval"
      extra={<span className="text-xs text-slate">{requests.length} pending</span>}
    >
      {requests.length === 0 ? (
        <Empty description="Nothing is waiting. Only changes that reduce detection queue here." />
      ) : (
        <Table<RuleChangeRequest>
          rowKey="id"
          dataSource={[...requests]}
          columns={columns}
          pagination={false}
          size="middle"
          scroll={{ x: 1040 }}
          expandable={{
            expandedRowRender: (row) =>
              row.check_report === null ? (
                <span className="text-xs text-slate">
                  No check report: the rule is being switched off, so there is nothing to check. The
                  backtest below it was taken when the change was requested.
                </span>
              ) : (
                <CheckReportPanel report={row.check_report} />
              ),
          }}
        />
      )}

      {decision !== null && (
        <DecisionModal
          request={decision.request}
          kind={decision.kind}
          onClose={() => {
            setDecision(null);
          }}
        />
      )}
    </Card>
  );
}

interface DecisionModalProps {
  readonly request: RuleChangeRequest;
  readonly kind: Decision;
  readonly onClose: () => void;
}

function DecisionModal({ request, kind, onClose }: DecisionModalProps): ReactNode {
  const [form] = Form.useForm<{ reason: string }>();
  const { message } = App.useApp();
  const approve = useApproveChange();
  const reject = useRejectChange();
  const [banner, setBanner] = useState<string | null>(null);

  async function submit(): Promise<void> {
    const values = await form.validateFields();
    try {
      if (kind === "approve") {
        await approve.mutateAsync({ requestId: request.id, reason: values.reason });
        // Approving and applying happen in one transaction, so this is
        // safe to state plainly rather than hedge.
        message.success(`${request.rule_id} updated and in force.`);
      } else {
        await reject.mutateAsync({ requestId: request.id, reason: values.reason });
        message.success(`${request.rule_id} left unchanged.`);
      }
      onClose();
    } catch (error) {
      setBanner(error instanceof Error ? error.message : "Something went wrong.");
    }
  }

  return (
    <Modal
      open
      title={
        kind === "approve"
          ? `Approve the change to ${request.rule_id}`
          : `Reject the change to ${request.rule_id}`
      }
      onCancel={onClose}
      onOk={() => {
        void submit();
      }}
      okText={kind === "approve" ? "Approve and apply" : "Reject"}
      okButtonProps={{ danger: kind === "reject" }}
      confirmLoading={approve.isPending || reject.isPending}
      destroyOnClose
    >
      <Form form={form} layout="vertical" className="mt-4">
        {banner !== null && <div className="mb-3 text-sm text-red-600">{banner}</div>}
        <p className="mb-3 text-sm text-slate">
          {kind === "approve"
            ? "The checks run again now, against the rule as it would go live — the report you acted on has to describe the version being applied, and the template's code may have been deployed over since the request."
            : "The rule is left exactly as it is. The request and your reason stay on the record."}
        </p>
        <Form.Item name="reason" label="Your reason" rules={reasonRules}>
          <Input.TextArea rows={3} placeholder="Circular 2026/14 confirms the higher limit" />
        </Form.Item>
      </Form>
    </Modal>
  );
}
