/**
 * Per-user actions: edit, deactivate or reactivate, reset, unlock.
 *
 * Each destructive action is behind a `Popconfirm` whose text says what
 * actually happens rather than "are you sure?" — resetting a password
 * ends that user's sessions, and an administrator should read that before
 * clicking, not discover it from a colleague.
 *
 * Two actions are disabled on your own row. The server refuses both, so
 * this only saves a round trip, but the message explains *why* instead of
 * letting someone wonder whether the button is broken.
 */

import {
  EditOutlined,
  KeyOutlined,
  StopOutlined,
  UndoOutlined,
  UnlockOutlined,
} from "@ant-design/icons";
import { App, Button, Popconfirm, Space, Tooltip } from "antd";
import { type ReactNode } from "react";

import {
  useDeactivateUser,
  useReactivateUser,
  useResetUserPassword,
  useUnlockUser,
} from "@/features/users/api/users.queries";
import { ApiError } from "@/shared/api/client";
import type { TemporaryPassword, User } from "@/shared/types/domain";

interface UserRowActionsProps {
  readonly user: User;
  /** The signed-in administrator, to disable self-directed actions. */
  readonly currentUserId: string | undefined;
  readonly onEdit: (user: User) => void;
  readonly onPasswordIssued: (issued: TemporaryPassword) => void;
}

export function UserRowActions({
  user,
  currentUserId,
  onEdit,
  onPasswordIssued,
}: UserRowActionsProps): ReactNode {
  // antd's `App` context, so a message renders with the configured theme
  // rather than the static default.
  const { message } = App.useApp();
  const deactivate = useDeactivateUser();
  const reactivate = useReactivateUser();
  const resetPassword = useResetUserPassword();
  const unlock = useUnlockUser();

  const isSelf = currentUserId === user.user_id;
  const isBusy =
    deactivate.isPending || reactivate.isPending || resetPassword.isPending || unlock.isPending;

  /** One failure path: the server's own wording is the useful one here. */
  const report = (error: unknown): void => {
    void message.error(
      error instanceof ApiError ? error.message : "Could not reach the server.",
    );
  };

  const handleDeactivate = async (): Promise<void> => {
    try {
      await deactivate.mutateAsync(user.user_id);
      void message.success(`${user.full_name} can no longer sign in.`);
    } catch (error) {
      report(error);
    }
  };

  const handleReactivate = async (): Promise<void> => {
    try {
      await reactivate.mutateAsync(user.user_id);
      void message.success(`${user.full_name} can sign in again.`);
    } catch (error) {
      report(error);
    }
  };

  const handleReset = async (): Promise<void> => {
    try {
      onPasswordIssued(await resetPassword.mutateAsync(user.user_id));
    } catch (error) {
      report(error);
    }
  };

  const handleUnlock = async (): Promise<void> => {
    try {
      await unlock.mutateAsync(user.user_id);
      void message.success("Lockout cleared. The existing password still works.");
    } catch (error) {
      report(error);
    }
  };

  return (
    <Space size="small">
      <Tooltip title="Change name or role">
        <Button
          type="text"
          size="small"
          aria-label={`Edit ${user.full_name}`}
          icon={<EditOutlined />}
          disabled={isBusy}
          onClick={() => {
            onEdit(user);
          }}
        />
      </Tooltip>

      <Popconfirm
        title="Issue a new one-time password?"
        description={
          <span className="block max-w-xs">
            Every session this user has open stops working, and the account can do
            nothing but change its password until they set one. The new password is
            shown to you once.
          </span>
        }
        okText="Issue password"
        onConfirm={() => {
          void handleReset();
        }}
      >
        <Tooltip title="Reset password">
          <Button
            type="text"
            size="small"
            aria-label={`Reset the password for ${user.full_name}`}
            icon={<KeyOutlined />}
            loading={resetPassword.isPending}
            disabled={isBusy}
          />
        </Tooltip>
      </Popconfirm>

      {user.is_locked ? (
        <Popconfirm
          title="Clear the lockout?"
          description={
            <span className="block max-w-xs">
              The password is left alone, so use this when the user still knows it.
              The failed attempts that caused the lockout stay in the audit trail.
            </span>
          }
          okText="Unlock"
          onConfirm={() => {
            void handleUnlock();
          }}
        >
          <Tooltip title="Clear the failed-login lockout">
            <Button
              type="text"
              size="small"
              aria-label={`Unlock ${user.full_name}`}
              icon={<UnlockOutlined />}
              loading={unlock.isPending}
              disabled={isBusy}
            />
          </Tooltip>
        </Popconfirm>
      ) : null}

      {user.is_active ? (
        <Popconfirm
          title="Revoke access?"
          description={
            <span className="block max-w-xs">
              The account is kept, along with everything it authored — accounts are
              never deleted, because dispositions and filings name their author. The
              next request from any live session fails.
            </span>
          }
          okText="Deactivate"
          okButtonProps={{ danger: true }}
          disabled={isSelf}
          onConfirm={() => {
            void handleDeactivate();
          }}
        >
          <Tooltip
            title={isSelf ? "You cannot deactivate your own account." : "Revoke access"}
          >
            <Button
              type="text"
              size="small"
              danger
              aria-label={`Deactivate ${user.full_name}`}
              icon={<StopOutlined />}
              loading={deactivate.isPending}
              disabled={isBusy || isSelf}
            />
          </Tooltip>
        </Popconfirm>
      ) : (
        <Tooltip title="Restore access. The password is untouched.">
          <Button
            type="text"
            size="small"
            aria-label={`Reactivate ${user.full_name}`}
            icon={<UndoOutlined />}
            loading={reactivate.isPending}
            disabled={isBusy}
            onClick={() => {
              void handleReactivate();
            }}
          />
        </Tooltip>
      )}
    </Space>
  );
}
