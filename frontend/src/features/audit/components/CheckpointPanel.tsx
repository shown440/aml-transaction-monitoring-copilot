/**
 * Signed checkpoints over the audit chain's head.
 *
 * Why this panel exists beside the chain verifier
 * -----------------------------------------------
 * The verifier answers "is the chain internally consistent?". It cannot
 * answer "is this the same chain as yesterday?", because it has no memory
 * of what the head used to be — a database superuser can rewrite a row and
 * recompute every hash after it, and the verifier reports a perfect chain.
 *
 * A checkpoint is that memory. The head's sequence and hash are signed
 * with a key that is not in the database, so a recomputed tail no longer
 * matches the signature.
 *
 * What the screen is careful to show
 * ----------------------------------
 * The **unanchored window**. Entries written since the last checkpoint are
 * not yet covered, so a rewrite confined to them would still pass. Showing
 * that number is the difference between "the chain is anchored" and the
 * truth, which is "the chain is anchored up to sequence N".
 *
 * And the **three separate verdicts** per checkpoint, because a valid
 * signature made with an untrusted key is not a corrupt row — it is
 * exactly what a re-signed chain looks like, and conflating the two would
 * hide the attack inside a green tick.
 */

import {
  DownloadOutlined,
  FileProtectOutlined,
  SafetyCertificateOutlined,
} from "@ant-design/icons";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Alert,
  App,
  Button,
  Card,
  Descriptions,
  Space,
  Table,
  Tag,
  Tooltip,
  Typography,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import { useState, type ReactNode } from "react";

import { apiClient } from "@/shared/api/client";
import { RoleGuard } from "@/shared/components/RoleGuard";
import { saveBlob } from "@/shared/utils/download";
import type {
  AuditCheckpoint,
  CheckpointStatus,
  CheckpointVerdict,
  Paged,
} from "@/shared/types/domain";
import { rolesAtLeast } from "@/shared/types/domain";
import { formatAuditTimestamp, formatCount, truncateHash } from "@/shared/utils/format";

const checkpointKeys = {
  all: ["audit", "checkpoints"] as const,
  status: () => [...checkpointKeys.all, "status"] as const,
  list: () => [...checkpointKeys.all, "list"] as const,
} as const;

/** One of the three facts a verdict reports, as a tag. */
function VerdictTag({
  ok,
  okLabel,
  failLabel,
  hint,
}: {
  readonly ok: boolean | null;
  readonly okLabel: string;
  readonly failLabel: string;
  readonly hint: string;
}): ReactNode {
  return (
    <Tooltip title={hint}>
      <Tag color={ok === true ? "success" : "error"} style={{ margin: 0 }}>
        {ok === true ? okLabel : failLabel}
      </Tag>
    </Tooltip>
  );
}

export function CheckpointPanel(): ReactNode {
  const { message } = App.useApp();
  const queryClient = useQueryClient();
  const [verdicts, setVerdicts] = useState<readonly CheckpointVerdict[] | null>(null);

  const status = useQuery({
    queryKey: checkpointKeys.status(),
    queryFn: ({ signal }) =>
      apiClient.get<CheckpointStatus>("/audit/checkpoints/status", { signal }),
  });

  const checkpoints = useQuery({
    queryKey: checkpointKeys.list(),
    queryFn: ({ signal }) =>
      apiClient.get<Paged<AuditCheckpoint>>("/audit/checkpoints", { signal }),
  });

  const sign = useMutation({
    mutationFn: () => apiClient.post<AuditCheckpoint>("/audit/checkpoints"),
    onSuccess: (checkpoint) => {
      message.success(
        `Signed the chain head at sequence ${formatCount(checkpoint.head_sequence)}.`,
      );
      void queryClient.invalidateQueries({ queryKey: checkpointKeys.all });
    },
    onError: (error: Error) => {
      message.error(error.message);
    },
  });

  const verify = useMutation({
    mutationFn: () =>
      apiClient.post<{ items: readonly CheckpointVerdict[]; checked: number; all_sound: boolean }>(
        "/audit/checkpoints/verify",
      ),
    onSuccess: (result) => {
      setVerdicts(result.items);
      if (result.all_sound) {
        message.success(`${formatCount(result.checked)} checkpoint(s) verified.`);
      } else {
        message.error("At least one checkpoint no longer holds. Read the reason on each row.");
      }
    },
    onError: (error: Error) => {
      message.error(error.message);
    },
  });

  const exportAll = useMutation({
    mutationFn: () => apiClient.fetchDocument("/audit/checkpoints/export"),
    onSuccess: (document) => {
      saveBlob(
        document.blob,
        document.filename === "" ? "audit-checkpoints.json" : document.filename,
      );
      message.success("Downloaded. Keep a copy outside this system — that is the point of it.");
    },
    onError: (error: Error) => {
      message.error(error.message);
    },
  });

  const columns: ColumnsType<AuditCheckpoint> = [
    {
      title: (
        <Tooltip title="The chain position this checkpoint committed to. Everything up to here is anchored.">
          Head
        </Tooltip>
      ),
      dataIndex: "head_sequence",
      width: 90,
      align: "right",
      render: (sequence: number) => (
        <span className="numeric-cell font-mono text-xs">{sequence}</span>
      ),
    },
    {
      title: "Signed",
      dataIndex: "signed_at",
      width: 215,
      render: (iso: string) => (
        <span className="font-mono text-xs">{formatAuditTimestamp(iso)}</span>
      ),
    },
    {
      title: (
        <Tooltip title="The hash that was signed. If the row at this sequence no longer has it, the chain was rewritten.">
          Head hash
        </Tooltip>
      ),
      dataIndex: "chain_head_hash",
      width: 150,
      render: (hash: string) => (
        <Tooltip title={<span className="font-mono text-xs">{hash}</span>}>
          <span className="font-mono text-xs text-slate">{truncateHash(hash, 8)}</span>
        </Tooltip>
      ),
    },
    {
      title: (
        <Tooltip title="Which key signed it. A valid signature from an unexpected key is what a re-signed chain looks like.">
          Key
        </Tooltip>
      ),
      dataIndex: "public_key_fingerprint",
      width: 150,
      render: (fingerprint: string, row) => (
        <Space size={4}>
          <span className="font-mono text-xs">{fingerprint}</span>
          {fingerprint === status.data?.trusted_public_key_fingerprint ? null : (
            <Tooltip title="Not the key this deployment is configured to trust.">
              <Tag color="warning" style={{ margin: 0 }}>
                unexpected
              </Tag>
            </Tooltip>
          )}
          <span className="text-xs text-slate">{row.algorithm}</span>
        </Space>
      ),
    },
    {
      title: "Verdict",
      key: "verdict",
      width: 320,
      render: (_value, row) => {
        const verdict = verdicts?.find((entry) => entry.checkpoint_id === row.checkpoint_id);
        if (verdict === undefined) {
          return <span className="text-xs text-slate">Not checked in this session</span>;
        }
        return (
          <Space direction="vertical" size={2}>
            <Space size={4} wrap>
              <VerdictTag
                ok={verdict.signature_valid}
                okLabel="signature"
                failLabel="signature"
                hint="Does the signature match this row's own contents? False means the stored row was altered."
              />
              <VerdictTag
                ok={verdict.key_is_trusted}
                okLabel="trusted key"
                failLabel="untrusted key"
                hint="Was it signed by the key this deployment trusts? A valid signature from another key is a re-signing."
              />
              <VerdictTag
                ok={verdict.chain_matches}
                okLabel="chain matches"
                failLabel="chain changed"
                hint="Does the audit entry at this sequence still have the hash that was signed?"
              />
            </Space>
            {verdict.is_sound ? null : (
              <Typography.Text type="danger" className="text-xs">
                {verdict.message}
              </Typography.Text>
            )}
          </Space>
        );
      },
    },
  ];

  const latest = status.data?.latest ?? null;
  const unanchored = status.data?.entries_since_latest ?? null;

  return (
    <Card
      title="Head anchoring"
      extra={
        <Space>
          {/* Exporting is a compliance act and is itself audited; signing
              writes, so it is admin-only. Rendering either button for a
              role the endpoint refuses would put a guaranteed 403 behind
              a visible control.

              `fallback={null}` on all three: these are inline controls in
              a card header, and the default fallback is a full-page
              "Not permitted" panel. Without it a supervisor opening the
              audit trail met three of those panels stacked across the
              card where the buttons belong. */}
          <RoleGuard allowedRoles={rolesAtLeast("compliance_officer")} fallback={null}>
            <Button
              icon={<DownloadOutlined />}
              loading={exportAll.isPending}
              onClick={() => {
                exportAll.mutate();
              }}
            >
              Export
            </Button>
          </RoleGuard>
          <RoleGuard allowedRoles={rolesAtLeast("compliance_officer")} fallback={null}>
            <Button
              icon={<SafetyCertificateOutlined />}
              loading={verify.isPending}
              onClick={() => {
                verify.mutate();
              }}
            >
              Verify checkpoints
            </Button>
          </RoleGuard>
          <RoleGuard allowedRoles={rolesAtLeast("admin")} fallback={null}>
            <Tooltip title="Signs the current head immediately, in addition to the daily job. Useful before an export or an examination.">
              <Button
                type="primary"
                icon={<FileProtectOutlined />}
                loading={sign.isPending}
                disabled={status.data?.is_configured === false}
                onClick={() => {
                  sign.mutate();
                }}
              >
                Sign now
              </Button>
            </Tooltip>
          </RoleGuard>
        </Space>
      }
    >
      <Space direction="vertical" size={12} className="w-full">
        {status.data === undefined ? null : (
          <Alert
            type={
              !status.data.is_configured
                ? "warning"
                : unanchored !== null && unanchored > 0
                  ? "info"
                  : "success"
            }
            showIcon
            message={
              status.data.is_configured
                ? "The chain's head is anchored"
                : "No signing key configured"
            }
            description={status.data.message}
          />
        )}

        {latest === null ? null : (
          <Descriptions size="small" bordered column={1}>
            <Descriptions.Item label="Anchored to sequence">
              <span className="font-mono text-xs">{formatCount(latest.head_sequence)}</span>
            </Descriptions.Item>
            <Descriptions.Item label="Signed at">
              <span className="font-mono text-xs">{formatAuditTimestamp(latest.signed_at)}</span>
            </Descriptions.Item>
            <Descriptions.Item
              label={
                <Tooltip title="Entries written since the last checkpoint. A rewrite confined to these would still verify.">
                  Unanchored entries
                </Tooltip>
              }
            >
              {unanchored === null ? (
                "—"
              ) : (
                <Tag color={unanchored === 0 ? "success" : "processing"} style={{ margin: 0 }}>
                  {formatCount(unanchored)}
                </Tag>
              )}
            </Descriptions.Item>
            <Descriptions.Item label="Trusted key">
              <span className="font-mono text-xs">
                {status.data?.trusted_public_key_fingerprint ?? "—"}
              </span>
            </Descriptions.Item>
          </Descriptions>
        )}

        <Table<AuditCheckpoint>
          rowKey="checkpoint_id"
          dataSource={[...(checkpoints.data?.items ?? [])]}
          columns={columns}
          loading={checkpoints.isPending}
          size="small"
          scroll={{ x: 900 }}
          pagination={false}
          locale={{
            emptyText:
              status.data?.is_configured === false
                ? "Checkpointing is not configured, so nothing has been signed."
                : "No checkpoints yet. The daily job signs one; “Sign now” does it immediately.",
          }}
        />
      </Space>
    </Card>
  );
}
