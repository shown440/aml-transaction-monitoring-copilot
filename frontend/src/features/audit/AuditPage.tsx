/**
 * Audit trail, with the hash-chain verifier.
 *
 * The verify button is the point of this screen. It re-walks the chain
 * server-side, recomputing every row hash, and reports the first sequence
 * that fails — which localises the earliest altered or deleted row.
 *
 * It is honest about what that proves. The chain makes tampering
 * **evident**, not impossible: someone with database superuser access can
 * rewrite a row and recompute the tail. Claiming more would be the kind
 * of overstatement an examiner tests, so the UI says so plainly.
 *
 * The checkpoint panel below is the answer to that residual case. It is a
 * separate card rather than a tab because the two questions are read
 * together: "is the chain consistent" and "is it the same chain as
 * yesterday" are only useful side by side.
 */

import { SafetyCertificateOutlined } from "@ant-design/icons";
import {
  Alert,
  App,
  Button,
  Card,
  Col,
  Input,
  Result,
  Row,
  Select,
  Space,
  Table,
  Tag,
  Tooltip,
  Typography,
} from "antd";
import type { ColumnsType } from "antd/es/table";
import { useMutation, useQuery } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";

import { CheckpointPanel } from "@/features/audit/components/CheckpointPanel";
import { apiClient } from "@/shared/api/client";
import { RoleGuard } from "@/shared/components/RoleGuard";
import { ErrorState, TableSkeleton } from "@/shared/components/states";
import { features } from "@/shared/config/environment";
import type { AuditEntry, ChainVerification, Paged } from "@/shared/types/domain";
import { rolesAtLeast } from "@/shared/types/domain";
import { formatAuditTimestamp, formatCount, humanise, truncateHash } from "@/shared/utils/format";

const auditKeys = {
  all: ["audit"] as const,
  list: (filters: Record<string, unknown>) => [...auditKeys.all, "list", filters] as const,
  actions: () => [...auditKeys.all, "actions"] as const,
} as const;

export function AuditPage(): ReactNode {
  const { message } = App.useApp();
  const [action, setAction] = useState<string | undefined>(undefined);
  const [entityId, setEntityId] = useState<string | undefined>(undefined);
  const [page, setPage] = useState(1);
  const [verification, setVerification] = useState<ChainVerification | null>(null);

  const pageSize = features.tablePageSize;

  const actions = useQuery({
    queryKey: auditKeys.actions(),
    queryFn: ({ signal }) =>
      apiClient.get<{ actions: readonly string[]; count: number }>("/audit/actions", { signal }),
    staleTime: Infinity,
  });

  const entries = useQuery({
    queryKey: auditKeys.list({ action, entityId, page }),
    queryFn: ({ signal }) =>
      apiClient.get<Paged<AuditEntry>>("/audit", {
        signal,
        query: {
          action,
          entity_id: entityId,
          limit: pageSize,
          offset: (page - 1) * pageSize,
        },
      }),
    placeholderData: (previous) => previous,
  });

  const verify = useMutation({
    mutationFn: () => apiClient.post<ChainVerification>("/audit/verify"),
    onSuccess: (result) => {
      setVerification(result);
      if (result.is_intact) {
        message.success(`Chain intact across ${formatCount(result.rows_checked)} entries.`);
      } else {
        message.error(`Chain broken at sequence ${String(result.first_broken_sequence)}.`);
      }
    },
    onError: (error: Error) => {
      message.error(error.message);
    },
  });

  const columns: ColumnsType<AuditEntry> = [
    {
      title: (
        <Tooltip title="Gapless chain position. A missing number means a row was deleted, which the verifier reports.">
          #
        </Tooltip>
      ),
      dataIndex: "sequence",
      width: 80,
      align: "right",
      render: (sequence: number) => (
        <span className="numeric-cell font-mono text-xs">{sequence}</span>
      ),
    },
    {
      title: "When",
      dataIndex: "occurred_at",
      width: 215,
      render: (iso: string) => (
        <span className="font-mono text-xs">{formatAuditTimestamp(iso)}</span>
      ),
    },
    {
      title: "Action",
      dataIndex: "action",
      width: 185,
      render: (value: string) => <Tag style={{ margin: 0 }}>{humanise(value)}</Tag>,
    },
    {
      title: "Actor",
      dataIndex: "actor_email",
      width: 190,
      // NULL for an unauthenticated event. A failed login has no verified
      // identity, and recording the claimed one as fact would let anyone
      // forge entries against another user's name.
      render: (email: string | null, row) =>
        email === null ? (
          <Tooltip title="No verified actor — an unauthenticated event, such as a failed sign-in.">
            <Tag style={{ margin: 0 }}>unauthenticated</Tag>
          </Tooltip>
        ) : (
          <span className="text-xs">
            {email}
            {row.actor_role === null ? null : (
              <span className="text-slate"> · {humanise(row.actor_role)}</span>
            )}
          </span>
        ),
    },
    {
      title: "Entity",
      key: "entity",
      width: 200,
      render: (_value, row) => (
        <span className="text-xs">
          {humanise(row.entity_type)}
          {row.entity_id === null ? null : (
            <>
              {" · "}
              <span
                className="cursor-pointer font-mono underline"
                onClick={() => {
                  setEntityId(row.entity_id ?? undefined);
                  setPage(1);
                }}
              >
                {row.entity_id}
              </span>
            </>
          )}
        </span>
      ),
    },
    {
      title: (
        <Tooltip title="Each row's hash commits to its predecessor's, so altering any historical row invalidates every hash after it.">
          Chain
        </Tooltip>
      ),
      key: "chain",
      width: 190,
      render: (_value, row) => (
        <Tooltip
          title={
            <span className="font-mono text-xs">
              prev {row.prev_hash}
              <br />
              this {row.row_hash}
            </span>
          }
        >
          <span className="font-mono text-xs text-slate">
            {truncateHash(row.prev_hash, 4)} → {truncateHash(row.row_hash, 4)}
          </span>
        </Tooltip>
      ),
    },
  ];

  return (
    <div className="flex flex-col gap-4">
      <Alert
        type="info"
        showIcon
        message="Append-only, hash-chained"
        description="Each entry commits to its predecessor's hash, and the table refuses UPDATE and DELETE at the database level. Altering any historical row would invalidate every hash after it, so tampering is detectable. A database superuser could still rewrite rows and recompute the tail — which is what the signed checkpoints below exist for: the head is signed with a key held outside the database, so a recomputed chain no longer matches the signature."
      />

      <Card
        title="Chain integrity"
        extra={
          /* Reading the trail needs `supervisor`; re-walking the chain
             needs `compliance_officer`, which is what this endpoint
             actually requires. Rendering the button for a supervisor
             produced a guaranteed 403 on click — the screen opened, the
             button was there, and it could never work. */
          <RoleGuard
            allowedRoles={rolesAtLeast("compliance_officer")}
            fallback={
              <Tooltip title="Re-walking the chain requires the compliance officer role or above.">
                <Button type="primary" icon={<SafetyCertificateOutlined />} disabled>
                  Verify the chain
                </Button>
              </Tooltip>
            }
          >
            <Button
              type="primary"
              icon={<SafetyCertificateOutlined />}
              loading={verify.isPending}
              onClick={() => {
                verify.mutate();
              }}
            >
              Verify the chain
            </Button>
          </RoleGuard>
        }
      >
        {verification === null ? (
          <Typography.Text type="secondary">
            Recomputes every row hash and reports the first break. Safe to run at any time — it only
            reads.
          </Typography.Text>
        ) : (
          <Result
            status={verification.is_intact ? "success" : "error"}
            title={verification.is_intact ? "Chain intact" : "Chain broken"}
            subTitle={verification.message}
            extra={
              <Space direction="vertical" size={2}>
                <Typography.Text type="secondary" className="text-xs">
                  {formatCount(verification.rows_checked)} entries verified
                </Typography.Text>
                {verification.head_hash === null ? null : (
                  <Typography.Text type="secondary" className="font-mono text-xs">
                    head {truncateHash(verification.head_hash, 12)}
                  </Typography.Text>
                )}
                {verification.first_broken_sequence === null ? null : (
                  <Typography.Text type="danger" className="text-xs">
                    Every entry before sequence {verification.first_broken_sequence} verifies, so
                    that is the earliest altered or deleted row.
                  </Typography.Text>
                )}
              </Space>
            }
          />
        )}
      </Card>

      <CheckpointPanel />

      <Card title="Audit entries">
        <Row gutter={[8, 8]} className="mb-4">
          <Col xs={24} sm={10}>
            <Select<string>
              allowClear
              placeholder="Filter by action"
              className="w-full"
              value={action ?? null}
              loading={actions.isPending}
              options={(actions.data?.actions ?? []).map((value) => ({
                value,
                label: humanise(value),
              }))}
              onChange={(value) => {
                setAction(value);
                setPage(1);
              }}
            />
          </Col>
          <Col xs={24} sm={10}>
            <Input
              allowClear
              placeholder="Filter by entity id (an alert, a filing, a user)"
              value={entityId}
              onChange={(event) => {
                setEntityId(event.target.value === "" ? undefined : event.target.value);
              }}
              onPressEnter={() => {
                setPage(1);
              }}
            />
          </Col>
        </Row>

        {entries.isPending ? (
          <TableSkeleton />
        ) : entries.isError ? (
          <ErrorState
            error={entries.error}
            onRetry={() => {
              void entries.refetch();
            }}
          />
        ) : (
          <Table<AuditEntry>
            rowKey="sequence"
            dataSource={[...entries.data.items]}
            columns={columns}
            loading={entries.isFetching}
            scroll={{ x: 1080 }}
            size="small"
            pagination={{
              current: page,
              pageSize,
              total: entries.data.total,
              showSizeChanger: false,
              showTotal: (total, range) =>
                `${formatCount(range[0])}–${formatCount(range[1])} of ${formatCount(total)}`,
              onChange: setPage,
            }}
            expandable={{
              expandedRowRender: (row) => (
                <pre className="m-0 overflow-x-auto rounded-brand bg-soft p-3 text-xs">
                  {JSON.stringify(row.payload, null, 2)}
                </pre>
              ),
              // Secrets are scrubbed before an entry is written, so an
              // expanded payload shows "***" where a credential was.
              rowExpandable: (row) => Object.keys(row.payload).length > 0,
            }}
          />
        )}
      </Card>
    </div>
  );
}
