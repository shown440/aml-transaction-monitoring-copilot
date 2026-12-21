/**
 * Every version of one template, and the two decisions open on a pending one.
 *
 * The validity interval is shown rather than the status alone, because
 * which version produced a document is resolved **by time**: an export
 * made last Tuesday used whichever version covered last Tuesday, and a
 * status flag cannot answer that question after the fact.
 *
 * Neither decision is offered to the author. The server refuses it and so
 * does a database constraint — the second signature has to be somebody
 * else's — and rejecting your own version would otherwise be recorded as
 * a review that never happened.
 */

import { App, Button, Drawer, Form, Input, Modal, Space, Table, Tag, Tooltip } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useState } from "react";
import type { ReactNode } from "react";

import {
  useActivateTemplateVersion,
  useRejectTemplateVersion,
  useTemplateVersions,
} from "@/features/filings/api/filings.queries";
import {
  FILING_REASON_MAX_LENGTH,
  FILING_REASON_MIN_LENGTH,
} from "@/features/filings/constants/api-endpoints";
import { useAuth } from "@/features/auth/AuthProvider";
import { RoleGuard } from "@/shared/components/RoleGuard";
import { ErrorState, TableSkeleton } from "@/shared/components/states";
import {
  rolesAtLeast,
  type FilingTemplateStatus,
  type FilingTemplateVersion,
} from "@/shared/types/domain";
import { formatDateTime, truncateHash } from "@/shared/utils/format";
import { validatedValues } from "@/shared/utils/forms";

interface TemplateVersionsDrawerProps {
  readonly code: string | null;
  readonly onClose: () => void;
}

const STATUS_COLOUR: Record<FilingTemplateStatus, string> = {
  pending: "gold",
  active: "green",
  superseded: "default",
  rejected: "red",
};

export function TemplateVersionsDrawer({ code, onClose }: TemplateVersionsDrawerProps): ReactNode {
  const versions = useTemplateVersions(code ?? undefined);
  const { user } = useAuth();
  const [deciding, setDeciding] = useState<{
    readonly version: FilingTemplateVersion;
    readonly kind: "activate" | "reject";
  } | null>(null);

  const columns: ColumnsType<FilingTemplateVersion> = [
    {
      title: "Version",
      dataIndex: "version",
      width: 100,
      render: (value: number) => <span className="font-mono">v{value}</span>,
    },
    {
      title: "Status",
      dataIndex: "status",
      width: 130,
      render: (value: FilingTemplateStatus) => <Tag color={STATUS_COLOUR[value]}>{value}</Tag>,
    },
    {
      title: "In force",
      key: "interval",
      width: 300,
      render: (_value, row) =>
        row.valid_from === null ? (
          <Tooltip title="A version with no interval has never produced a document.">
            <span className="text-muted">never</span>
          </Tooltip>
        ) : (
          <span className="text-muted">
            {formatDateTime(row.valid_from)} →{" "}
            {row.valid_to === null ? "now" : formatDateTime(row.valid_to)}
          </span>
        ),
    },
    {
      title: "Fields",
      key: "fields",
      width: 110,
      render: (_value, row) =>
        `${String(row.body.header.length)} + ${String(row.body.rows.length)}`,
    },
    {
      title: "Checksum",
      dataIndex: "checksum",
      width: 130,
      render: (value: string) => <span className="font-mono text-xs">{truncateHash(value)}</span>,
    },
    {
      title: "Notes",
      dataIndex: "notes",
      render: (value: string, row) => (
        <Space direction="vertical" size={0}>
          <span>{value === "" ? "—" : value}</span>
          {row.decision_reason === "" ? null : (
            <span className="text-muted text-xs">Decision: {row.decision_reason}</span>
          )}
        </Space>
      ),
    },
    {
      title: "",
      key: "actions",
      width: 180,
      render: (_value, row) =>
        row.status !== "pending" ? null : row.authored_by !== null &&
          row.authored_by === user?.user_id ? (
          <Tooltip title="You authored this version. Putting it in force needs a second person — the database refuses this as well.">
            <Tag>awaiting someone else</Tag>
          </Tooltip>
        ) : (
          <RoleGuard allowedRoles={rolesAtLeast("compliance_officer")} fallback={null}>
            <Space size={4}>
              <Button
                size="small"
                danger
                onClick={() => {
                  setDeciding({ version: row, kind: "reject" });
                }}
              >
                Refuse
              </Button>
              <Button
                size="small"
                type="primary"
                onClick={() => {
                  setDeciding({ version: row, kind: "activate" });
                }}
              >
                Put in force
              </Button>
            </Space>
          </RoleGuard>
        ),
    },
  ];

  return (
    <Drawer
      open={code !== null}
      onClose={onClose}
      width={1000}
      destroyOnClose
      title={`${code ?? ""} — versions`}
    >
      {versions.isError ? (
        <ErrorState
          error={versions.error}
          onRetry={() => {
            void versions.refetch();
          }}
        />
      ) : versions.isPending ? (
        <TableSkeleton />
      ) : (
        <Table<FilingTemplateVersion>
          rowKey="id"
          size="small"
          columns={columns}
          dataSource={[...versions.data.versions]}
          pagination={false}
        />
      )}

      <VersionDecisionModal
        code={code ?? ""}
        deciding={deciding}
        onClose={() => {
          setDeciding(null);
        }}
      />
    </Drawer>
  );
}

/**
 * Confirms a decision on a pending version, with the reason recorded.
 *
 * Activation says what it will do to the previous version: the two
 * intervals meet exactly, so nothing is claimed by both and nothing by
 * neither.
 */
function VersionDecisionModal({
  code,
  deciding,
  onClose,
}: {
  readonly code: string;
  readonly deciding: {
    readonly version: FilingTemplateVersion;
    readonly kind: "activate" | "reject";
  } | null;
  readonly onClose: () => void;
}): ReactNode {
  const [form] = Form.useForm<{ reason: string }>();
  const { message } = App.useApp();
  const activate = useActivateTemplateVersion();
  const reject = useRejectTemplateVersion();

  if (deciding === null) return null;
  const { version, kind } = deciding;

  const submit = async (): Promise<void> => {
    const values = await validatedValues(form);
    if (values === null) return;
    try {
      const input = { versionId: version.id, code, reason: values.reason };
      if (kind === "activate") {
        await activate.mutateAsync(input);
        message.success(`v${String(version.version)} is now producing documents.`);
      } else {
        await reject.mutateAsync(input);
        message.success(`v${String(version.version)} was refused.`);
      }
      form.resetFields();
      onClose();
    } catch (error) {
      message.error(error instanceof Error ? error.message : "The decision was refused.");
    }
  };

  return (
    <Modal
      open
      destroyOnClose
      title={
        kind === "activate"
          ? `Put v${String(version.version)} into force?`
          : `Refuse v${String(version.version)}?`
      }
      okText={kind === "activate" ? "Put in force" : "Refuse"}
      okButtonProps={{
        danger: kind === "reject",
        loading: activate.isPending || reject.isPending,
      }}
      onOk={() => {
        void submit();
      }}
      onCancel={() => {
        form.resetFields();
        onClose();
      }}
    >
      <p>
        {kind === "activate"
          ? "The version in force now closes at the same instant this one opens, so every document already produced keeps naming the version that produced it."
          : "The mapping is kept with your reason on it. Nothing it would have produced is affected."}
      </p>
      <Form form={form} layout="vertical" preserve={false}>
        <Form.Item
          name="reason"
          label="Reason"
          rules={[
            {
              required: true,
              min: FILING_REASON_MIN_LENGTH,
              message: `The server records this against your name and refuses fewer than ${String(FILING_REASON_MIN_LENGTH)} characters.`,
            },
          ]}
        >
          <Input.TextArea
            rows={3}
            maxLength={FILING_REASON_MAX_LENGTH}
            showCount
            placeholder={
              kind === "activate"
                ? "What you checked this mapping against."
                : "What is wrong with it."
            }
          />
        </Form.Item>
      </Form>
    </Modal>
  );
}
