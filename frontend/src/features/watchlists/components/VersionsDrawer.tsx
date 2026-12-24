/**
 * One list's uploaded history, and the decision a pending version needs.
 *
 * The history an examiner reads: what was uploaded, by whom, what it
 * changed, who activated it, and the window it screened in. Nothing is
 * deleted — a `superseded` version is kept because an alert raised while
 * it was in force has to stay able to name it.
 *
 * Activation and rejection live here rather than on the upload screen,
 * because the person deciding is never the person who uploaded. They are
 * reading this drawer precisely to check somebody else's file.
 */

import { App, Button, Drawer, Form, Input, Modal, Space, Table, Tag, Tooltip } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useState } from "react";
import type { ReactNode } from "react";

import {
  useActivateVersion,
  useRejectVersion,
  useWatchlistVersions,
} from "@/features/watchlists/api/watchlists.queries";
import {
  WATCHLIST_REASON_MAX_LENGTH,
  WATCHLIST_REASON_MIN_LENGTH,
} from "@/features/watchlists/constants/api-endpoints";
import { EntriesDrawer } from "@/features/watchlists/components/EntriesDrawer";
import { RoleGuard } from "@/shared/components/RoleGuard";
import { ErrorState, TableSkeleton } from "@/shared/components/states";
import { rolesAtLeast, type WatchlistVersion } from "@/shared/types/domain";
import { formatCount, formatDateTime, truncateHash } from "@/shared/utils/format";
import { validatedValues } from "@/shared/utils/forms";

const STATUS_COLOURS: Record<WatchlistVersion["status"], string> = {
  pending: "orange",
  active: "green",
  superseded: "default",
  rejected: "red",
};

interface VersionsDrawerProps {
  readonly code: string | undefined;
  readonly onClose: () => void;
}

interface Decision {
  readonly version: WatchlistVersion;
  readonly kind: "activate" | "reject";
}

export function VersionsDrawer({ code, onClose }: VersionsDrawerProps): ReactNode {
  const versions = useWatchlistVersions(code);
  const [decision, setDecision] = useState<Decision | null>(null);
  const [entriesFor, setEntriesFor] = useState<WatchlistVersion | null>(null);

  const columns: ColumnsType<WatchlistVersion> = [
    {
      title: "Version",
      dataIndex: "version",
      width: 110,
      render: (version: number, row) => (
        <Space size={4} direction="vertical">
          <span className="font-mono font-semibold">v{version}</span>
          <Tag color={STATUS_COLOURS[row.status]} style={{ margin: 0 }}>
            {row.status}
          </Tag>
        </Space>
      ),
    },
    {
      title: "Names",
      dataIndex: "entry_count",
      width: 160,
      align: "right",
      render: (count: number, row) => (
        <Space size={4} direction="vertical" align="end">
          <Button
            type="link"
            size="small"
            disabled={count === 0}
            onClick={() => {
              setEntriesFor(row);
            }}
          >
            {formatCount(count)}
          </Button>
          <span className="text-muted text-xs">
            +{formatCount(row.added_count)} / −{formatCount(row.removed_count)}
          </span>
        </Space>
      ),
    },
    {
      title: "In force",
      key: "validity",
      width: 230,
      render: (_value, row) =>
        row.valid_from === null ? (
          <span className="text-muted">never activated</span>
        ) : (
          <span className="text-xs">
            {formatDateTime(row.valid_from)}
            {" → "}
            {row.valid_to === null ? "now" : formatDateTime(row.valid_to)}
          </span>
        ),
    },
    {
      title: "File",
      key: "file",
      width: 200,
      render: (_value, row) => (
        <Tooltip title={`${row.source_filename} · checksum ${row.checksum}`}>
          <span className="font-mono text-xs">
            {row.source_format.toUpperCase()} · {truncateHash(row.checksum)}
          </span>
        </Tooltip>
      ),
    },
    {
      title: "Decision",
      key: "decision",
      render: (_value, row) =>
        row.status === "pending" ? (
          <RoleGuard
            allowedRoles={rolesAtLeast("compliance_officer")}
            fallback={<span className="text-muted">awaiting a compliance officer</span>}
          >
            <Space size={4}>
              <Button
                size="small"
                type="primary"
                onClick={() => {
                  setDecision({ version: row, kind: "activate" });
                }}
              >
                Activate
              </Button>
              <Button
                size="small"
                danger
                onClick={() => {
                  setDecision({ version: row, kind: "reject" });
                }}
              >
                Reject
              </Button>
            </Space>
          </RoleGuard>
        ) : (
          <span className="text-muted text-xs">{row.decision_reason || "—"}</span>
        ),
    },
  ];

  return (
    <Drawer
      open={code !== undefined}
      width={960}
      title={code === undefined ? "Versions" : `${code} — uploaded versions`}
      onClose={onClose}
      destroyOnClose
    >
      {versions.isPending ? <TableSkeleton rows={4} /> : null}
      {versions.isError ? (
        <ErrorState
          error={versions.error}
          onRetry={() => {
            void versions.refetch();
          }}
        />
      ) : null}
      {versions.isSuccess ? (
        <Table<WatchlistVersion>
          rowKey="id"
          size="small"
          columns={columns}
          dataSource={[...versions.data.versions]}
          pagination={false}
        />
      ) : null}

      <DecisionModal
        decision={decision}
        code={code ?? ""}
        onClose={() => {
          setDecision(null);
        }}
      />
      <EntriesDrawer
        version={entriesFor}
        onClose={() => {
          setEntriesFor(null);
        }}
      />
    </Drawer>
  );
}

interface DecisionForm {
  /** Optional on an activation, required on a rejection. */
  readonly reason?: string;
}

/**
 * Confirms a decision on a pending version.
 *
 * Rejection requires a reason and activation does not — asymmetric on
 * purpose. A rejected file is a refusal somebody will be asked about, and
 * the reason is the whole record of it; an activation's evidence is the
 * version row itself, with its counts and checksum.
 */
function DecisionModal({
  decision,
  code,
  onClose,
}: {
  readonly decision: Decision | null;
  readonly code: string;
  readonly onClose: () => void;
}): ReactNode {
  const [form] = Form.useForm<DecisionForm>();
  const { message } = App.useApp();
  const activate = useActivateVersion();
  const reject = useRejectVersion();

  if (decision === null) return null;
  const rejecting = decision.kind === "reject";
  const pending = activate.isPending || reject.isPending;

  const submit = async (): Promise<void> => {
    const values = await validatedValues(form);
    if (values === null) return;
    const input = {
      versionId: decision.version.id,
      code,
      reason: values.reason ?? "",
    };
    try {
      if (rejecting) await reject.mutateAsync(input);
      else await activate.mutateAsync(input);
      message.success(
        rejecting
          ? `v${String(decision.version.version)} was rejected and its names discarded.`
          : `v${String(decision.version.version)} is now the list in force.`,
      );
      form.resetFields();
      onClose();
    } catch (error) {
      message.error(error instanceof Error ? error.message : "The decision was refused.");
    }
  };

  return (
    <Modal
      open
      title={
        rejecting
          ? `Reject v${String(decision.version.version)} of ${code}?`
          : `Activate v${String(decision.version.version)} of ${code}?`
      }
      okText={rejecting ? "Reject the file" : "Activate"}
      okButtonProps={{ danger: rejecting, loading: pending }}
      onOk={() => {
        void submit();
      }}
      onCancel={() => {
        form.resetFields();
        onClose();
      }}
      destroyOnClose
    >
      <p className="text-muted mb-3">
        {rejecting
          ? "The names are discarded and the version row is kept as the record that a file was uploaded and refused."
          : `${formatCount(decision.version.entry_count)} names start screening from the moment this is activated, and the version currently in force is closed at the same instant.`}
      </p>
      {!rejecting && decision.version.removed_count > decision.version.added_count ? (
        <p className="mb-3 text-warning">
          This version removes {formatCount(decision.version.removed_count)} names and adds{" "}
          {formatCount(decision.version.added_count)}. Confirm that against the publisher&rsquo;s
          own figure first.
        </p>
      ) : null}
      <Form form={form} layout="vertical" requiredMark={rejecting}>
        <Form.Item
          name="reason"
          label={rejecting ? "Reason" : "Note (optional)"}
          rules={
            rejecting
              ? [
                  { required: true, message: "A reason is required." },
                  {
                    min: WATCHLIST_REASON_MIN_LENGTH,
                    message: `At least ${String(WATCHLIST_REASON_MIN_LENGTH)} characters.`,
                  },
                  { max: WATCHLIST_REASON_MAX_LENGTH, message: "That is too long to store." },
                ]
              : [{ max: WATCHLIST_REASON_MAX_LENGTH, message: "That is too long to store." }]
          }
        >
          <Input.TextArea
            rows={3}
            placeholder={
              rejecting
                ? "Row count is half the publisher's figure; download looks truncated"
                : "Counts reconciled against the publisher's figure"
            }
          />
        </Form.Item>
      </Form>
    </Modal>
  );
}
