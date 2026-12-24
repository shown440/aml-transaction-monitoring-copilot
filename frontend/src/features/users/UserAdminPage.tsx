/**
 * User administration: the directory, and every action on an account.
 *
 * Admin-only, and gated twice over — the route wraps it in a `RoleGuard`
 * and every endpoint behind it depends on `RequireAdmin`. The guard keeps
 * a supervisor from reaching a screen whose every call would 403; the
 * dependency is what actually stops them.
 *
 * ## Why there is no delete
 *
 * Deactivation is as far as this screen goes, because the backend offers
 * nothing further. Dispositions, filings and audit entries name their
 * author, and deleting the row would leave those records pointing at
 * nothing — a hole in exactly the trail an examiner follows. The column
 * showing a deactivated account is therefore permanent, which is the
 * intended outcome rather than an unfinished one.
 */

import { LockOutlined, UserAddOutlined } from "@ant-design/icons";
import { Button, Card, Space, Table, Tag, Tooltip, Typography } from "antd";
import type { ColumnsType, TablePaginationConfig } from "antd/es/table";
import { useMemo, useState, type ReactNode } from "react";

import { useAuth } from "@/features/auth/AuthProvider";
import {
  useUserList,
  type UserFilters as UserFilterValues,
} from "@/features/users/api/users.queries";
import { TemporaryPasswordModal } from "@/features/users/components/TemporaryPasswordModal";
import { UserFilters } from "@/features/users/components/UserFilters";
import { UserFormModal } from "@/features/users/components/UserFormModal";
import { UserRowActions } from "@/features/users/components/UserRowActions";
import { EmptyState, ErrorState, TableSkeleton } from "@/shared/components/states";
import { features } from "@/shared/config/environment";
import type { TemporaryPassword, User, UserRole } from "@/shared/types/domain";
import { formatCount, formatDateTime, formatRelative, humanise } from "@/shared/utils/format";

/** Deliberately not the risk palette: a role is not a severity. */
const ROLE_COLOUR: Record<UserRole, string> = {
  analyst: "default",
  supervisor: "blue",
  compliance_officer: "purple",
  admin: "gold",
};

export function UserAdminPage(): ReactNode {
  const { user: currentUser } = useAuth();
  const [filters, setFilters] = useState<UserFilterValues>({ page: 1 });
  const [editing, setEditing] = useState<User | null>(null);
  const [isFormOpen, setIsFormOpen] = useState(false);
  // Held in state rather than shown from the mutation result, because the
  // modal must survive the list refetch that follows the mutation.
  const [issued, setIssued] = useState<TemporaryPassword | null>(null);

  const query = useUserList(filters);

  const handleEdit = (user: User): void => {
    setEditing(user);
    setIsFormOpen(true);
  };

  const columns = useMemo<ColumnsType<User>>(
    () => [
      {
        title: "User",
        dataIndex: "full_name",
        render: (fullName: string, row) => (
          <div className="min-w-0">
            <div className="truncate font-medium">
              {fullName}
              {row.user_id === currentUser?.user_id ? (
                <Tag className="ml-2" color="cyan">
                  You
                </Tag>
              ) : null}
            </div>
            <div className="truncate text-xs text-slate">{row.email}</div>
          </div>
        ),
      },
      {
        title: "Role",
        dataIndex: "role",
        width: 170,
        render: (role: UserRole) => <Tag color={ROLE_COLOUR[role]}>{humanise(role)}</Tag>,
      },
      {
        title: "Status",
        key: "status",
        width: 230,
        render: (_value, row) => (
          <Space size={4} wrap>
            <Tag color={row.is_active ? "green" : "red"}>
              {row.is_active ? "Active" : "Deactivated"}
            </Tag>
            {row.is_locked ? (
              <Tooltip title="Too many failed sign-ins. Clear the lockout to let them back in.">
                <Tag color="volcano" icon={<LockOutlined />}>
                  Locked
                </Tag>
              </Tooltip>
            ) : null}
            {row.must_change_password ? (
              <Tooltip title="Holding a temporary password. Every endpoint but change-password is refused until they set their own.">
                <Tag color="orange">Must rotate</Tag>
              </Tooltip>
            ) : null}
          </Space>
        ),
      },
      {
        title: "Last signed in",
        dataIndex: "last_login_at",
        width: 170,
        render: (iso: string | null) =>
          iso === null ? (
            <span className="text-xs text-slate">Never</span>
          ) : (
            <Tooltip title={formatDateTime(iso)}>
              <span className="text-xs">{formatRelative(iso)}</span>
            </Tooltip>
          ),
      },
      {
        title: "Created",
        dataIndex: "created_at",
        width: 170,
        render: (iso: string) => <span className="text-xs">{formatDateTime(iso)}</span>,
      },
      {
        title: "Actions",
        key: "actions",
        width: 150,
        fixed: "right",
        render: (_value, row) => (
          <UserRowActions
            user={row}
            currentUserId={currentUser?.user_id}
            onEdit={handleEdit}
            onPasswordIssued={setIssued}
          />
        ),
      },
    ],
    [currentUser?.user_id],
  );

  const pagination: TablePaginationConfig = {
    current: filters.page ?? 1,
    pageSize: query.data?.limit ?? features.tablePageSize,
    total: query.data?.total ?? 0,
    showSizeChanger: false,
    showTotal: (total, range) =>
      `${formatCount(range[0])}–${formatCount(range[1])} of ${formatCount(total)}`,
    onChange: (nextPage) => {
      setFilters((previous) => ({ ...previous, page: nextPage }));
    },
  };

  return (
    <Card
      title="Users and roles"
      extra={
        <Button
          type="primary"
          icon={<UserAddOutlined />}
          onClick={() => {
            setEditing(null);
            setIsFormOpen(true);
          }}
        >
          Create user
        </Button>
      }
    >
      <Typography.Paragraph type="secondary" className="text-xs">
        Roles are ranked: an analyst works the queue, a supervisor also reads the audit
        trail, a compliance officer approves filings, and an administrator can use this
        screen. Maker-checker needs two distinct user ids, so a one-person deployment
        cannot approve its own filings however the roles are arranged.
      </Typography.Paragraph>

      <UserFilters
        filters={filters}
        onChange={setFilters}
        onRefresh={() => {
          void query.refetch();
        }}
        isFetching={query.isFetching}
      />

      {query.isPending ? (
        <TableSkeleton />
      ) : query.isError ? (
        <ErrorState
          error={query.error}
          onRetry={() => {
            void query.refetch();
          }}
        />
      ) : (
        <Table<User>
          rowKey="user_id"
          dataSource={[...query.data.users]}
          columns={columns}
          pagination={pagination}
          loading={query.isFetching}
          scroll={{ x: 1040 }}
          size="middle"
          virtual={query.data.users.length > features.tableVirtualThreshold}
          locale={{
            emptyText: (
              <EmptyState description="No users match these filters. Clear a filter, or create an account." />
            ),
          }}
          rowClassName={(row) => (row.is_active ? "" : "opacity-60")}
        />
      )}

      <UserFormModal
        isOpen={isFormOpen}
        editing={editing}
        onClose={() => {
          setIsFormOpen(false);
          setEditing(null);
        }}
        onCreated={setIssued}
      />

      <TemporaryPasswordModal
        issued={issued}
        onClose={() => {
          setIssued(null);
        }}
      />
    </Card>
  );
}
