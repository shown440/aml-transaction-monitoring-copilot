/**
 * Set your own password.
 *
 * Reached two ways, and the screen tells them apart:
 *
 * - voluntarily, from the account menu
 * - compulsorily, because the account holds a temporary password someone
 *   else issued. The backend admits such a session but refuses every
 *   role-guarded endpoint, so the router sends it here and nowhere else.
 *   In that case there is no way back out except changing the password or
 *   signing out, which is the point.
 *
 * Rendered outside the application shell on purpose. A forced rotation
 * must not show a navigation sidebar full of links that would all fail,
 * and a voluntary one is a short focused form that reads better without
 * the chrome.
 *
 * ## Success signs you out
 *
 * The server moves `password_changed_at` to now and refuses every access
 * token minted before that instant — including the one this page is
 * holding. So the screen does not try to carry on: it reports what
 * happened and sends the user to sign in with the password they have just
 * chosen.
 */

import { LockOutlined, SafetyOutlined } from "@ant-design/icons";
import { Alert, App, Button, Card, Form, Input, Space, Typography } from "antd";
import { useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";

import { useChangePassword } from "@/features/auth/api/auth.queries";
import { useAuth } from "@/features/auth/AuthProvider";
import {
  confirmPasswordRule,
  differentFromCurrentRule,
  passwordSchema,
  PASSWORD_MIN_LENGTH,
} from "@/features/auth/validators/password.validators";
import { ApiError } from "@/shared/api/client";
import { branding } from "@/shared/config/environment";
import { paths } from "@/shared/config/paths";
import { zodRule } from "@/shared/utils/zod-rule";

interface ChangePasswordFormValues {
  readonly current_password: string;
  readonly new_password: string;
  readonly confirm_password: string;
}

export function ChangePasswordPage(): ReactNode {
  const [form] = Form.useForm<ChangePasswordFormValues>();
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const { user, logout } = useAuth();
  const { message } = App.useApp();
  const changePassword = useChangePassword();
  const navigate = useNavigate();

  const isForced = user?.must_change_password === true;

  const handleSubmit = async (values: ChangePasswordFormValues): Promise<void> => {
    setErrorMessage(null);
    try {
      await changePassword.mutateAsync({
        currentPassword: values.current_password,
        newPassword: values.new_password,
      });

      void message.success("Password changed. Sign in again with the new one.");
      // The token this page holds is already refused, so `logout` clears
      // local state and the failed server call is handled as a no-op.
      await logout();
      navigate(paths.login, { replace: true });
    } catch (error) {
      if (!(error instanceof ApiError)) {
        setErrorMessage("Could not reach the server. Check your connection.");
        return;
      }

      // A rejected new password belongs on its field, not in a banner —
      // the message names exactly what the password is missing.
      if (error.code === "weak_password") {
        form.setFields([{ name: "new_password", errors: [error.message] }]);
        return;
      }
      // A wrong current password is the other field-level failure. The
      // server returns a 401 for it, which the client was told not to
      // treat as an expired session.
      if (error.code === "invalid_credentials") {
        form.setFields([{ name: "current_password", errors: [error.message] }]);
        return;
      }
      setErrorMessage(error.message);
    }
  };

  return (
    <div className="flex min-h-screen items-center justify-center bg-soft p-4">
      <div className="w-full max-w-md">
        <div className="mb-6 text-center">
          <div
            className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-brand text-2xl font-bold text-white"
            style={{ background: "var(--brand-primary)" }}
          >
            {branding.logoGlyph}
          </div>
          <Typography.Title level={3} style={{ marginBottom: 4 }}>
            {isForced ? "Set your password" : "Change your password"}
          </Typography.Title>
          <Typography.Text type="secondary">{user?.email}</Typography.Text>
        </div>

        <Card className="shadow-soft">
          {isForced ? (
            <Alert
              type="warning"
              showIcon
              className="mb-4"
              message="A temporary password is in use"
              description="Somebody else issued the password you signed in with, so this session can do nothing else until you set one only you know. Every other screen is refused by the server, not just hidden."
            />
          ) : null}

          {errorMessage !== null ? (
            <Alert
              type="error"
              showIcon
              className="mb-4"
              message={errorMessage}
              closable
              onClose={() => {
                setErrorMessage(null);
              }}
            />
          ) : null}

          <Form<ChangePasswordFormValues>
            form={form}
            layout="vertical"
            requiredMark={false}
            scrollToFirstError
            disabled={changePassword.isPending}
            onFinish={(values) => {
              void handleSubmit(values);
            }}
          >
            <Form.Item
              name="current_password"
              label={isForced ? "Temporary password" : "Current password"}
              rules={[{ required: true, message: "Enter your current password." }]}
            >
              <Input.Password
                prefix={<LockOutlined />}
                autoComplete="current-password"
                size="large"
                autoFocus
              />
            </Form.Item>

            <Form.Item
              name="new_password"
              label="New password"
              rules={[
                { required: true, message: "Choose a new password." },
                zodRule(passwordSchema),
                differentFromCurrentRule(() => form.getFieldValue("current_password")),
              ]}
              extra={`At least ${String(PASSWORD_MIN_LENGTH)} characters, with an upper-case letter, a lower-case letter, a digit and a symbol.`}
            >
              <Input.Password
                prefix={<SafetyOutlined />}
                autoComplete="new-password"
                size="large"
              />
            </Form.Item>

            <Form.Item
              name="confirm_password"
              label="Repeat the new password"
              dependencies={["new_password"]}
              rules={[
                { required: true, message: "Repeat the new password." },
                confirmPasswordRule(() => form.getFieldValue("new_password")),
              ]}
            >
              <Input.Password
                prefix={<SafetyOutlined />}
                autoComplete="new-password"
                size="large"
              />
            </Form.Item>

            <Space direction="vertical" size="small" className="w-full">
              <Button
                type="primary"
                htmlType="submit"
                size="large"
                block
                loading={changePassword.isPending}
                disabled={changePassword.isPending}
              >
                Change password
              </Button>

              <Button
                type="text"
                block
                disabled={changePassword.isPending}
                onClick={() => {
                  // A forced rotation has nowhere to go back to: every
                  // other screen is refused. Signing out is the only
                  // honest alternative to finishing the form.
                  if (isForced) {
                    void logout().then(() => {
                      navigate(paths.login, { replace: true });
                    });
                  } else {
                    navigate(paths.dashboard);
                  }
                }}
              >
                {isForced ? "Sign out instead" : "Back to the dashboard"}
              </Button>
            </Space>
          </Form>
        </Card>

        <div className="mt-6 text-center text-xs text-slate">
          Changing your password ends every session on this account, including this one.
        </div>
      </div>
    </div>
  );
}
