/**
 * Sign-in screen.
 *
 * The error handling is the interesting part. The API returns the same
 * message for a wrong password and an unknown email — on purpose, so the
 * form cannot be used to discover which accounts exist — and this screen
 * shows that message verbatim rather than guessing at something more
 * helpful. A lockout is the one case that gets a specific message,
 * because the user genuinely needs to know to wait.
 */

import { LockOutlined, UserOutlined } from "@ant-design/icons";
import { Alert, Button, Card, Form, Input, Typography } from "antd";
import { useState, type ReactNode } from "react";
import { useLocation, useNavigate } from "react-router-dom";

import { ApiError } from "@/shared/api/client";
import { useAuth } from "@/features/auth/AuthProvider";
import { paths } from "@/shared/config/paths";
import { branding, isDevelopment } from "@/shared/config/environment";

interface LoginFormValues {
  readonly email: string;
  readonly password: string;
}

export function LoginPage(): ReactNode {
  const [form] = Form.useForm<LoginFormValues>();
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const { login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const redirectTo =
    (location.state as { from?: string } | null)?.from ?? paths.dashboard;

  const handleSubmit = async (values: LoginFormValues): Promise<void> => {
    setIsSubmitting(true);
    setErrorMessage(null);
    try {
      await login(values.email, values.password);
      navigate(redirectTo, { replace: true });
    } catch (error) {
      if (error instanceof ApiError) {
        // 429 is the one case worth rephrasing: the user has to wait, and
        // saying so is more useful than repeating "invalid credentials".
        if (error.status === 429) {
          const seconds = error.details.retry_after_seconds;
          setErrorMessage(
            typeof seconds === "number"
              ? `Too many failed attempts. Try again in ${String(Math.ceil(seconds / 60))} minute(s).`
              : "Too many failed attempts. Try again shortly.",
          );
        } else {
          setErrorMessage(error.message);
        }

        // A weak-password rejection belongs on the field, not in a banner.
        if (error.code === "weak_password") {
          form.setFields([{ name: "password", errors: [error.message] }]);
        }
      } else {
        setErrorMessage("Could not reach the server. Check your connection.");
      }
    } finally {
      setIsSubmitting(false);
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
            {branding.appShortName}
          </Typography.Title>
          <Typography.Text type="secondary">{branding.tagline}</Typography.Text>
        </div>

        <Card className="shadow-soft">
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

          <Form<LoginFormValues>
            form={form}
            layout="vertical"
            requiredMark={false}
            onFinish={(values) => {
              void handleSubmit(values);
            }}
            // Jumps to the first invalid field rather than leaving the
            // user to find it.
            scrollToFirstError
            disabled={isSubmitting}
          >
            <Form.Item
              name="email"
              label="Email"
              rules={[
                { required: true, message: "Enter your email address." },
                { type: "email", message: "That does not look like an email address." },
              ]}
            >
              <Input
                prefix={<UserOutlined />}
                placeholder="analyst@example.com"
                autoComplete="username"
                size="large"
                autoFocus
              />
            </Form.Item>

            <Form.Item
              name="password"
              label="Password"
              rules={[{ required: true, message: "Enter your password." }]}
            >
              <Input.Password
                prefix={<LockOutlined />}
                placeholder="••••••••••••"
                autoComplete="current-password"
                size="large"
              />
            </Form.Item>

            <Button
              type="primary"
              htmlType="submit"
              size="large"
              block
              loading={isSubmitting}
              disabled={isSubmitting}
            >
              Sign in
            </Button>
          </Form>

          {/* Shown only in development, and it names the file rather than
              printing a password — a credential rendered into a login page
              is a credential in every screenshot of it. */}
          {isDevelopment ? (
            <Alert
              type="info"
              className="mt-4"
              message="Demo accounts"
              description={
                <span className="text-xs">
                  Four roles are seeded by <code>make seed</code>: analyst, supervisor,
                  compliance officer and admin. Addresses and passwords are in{" "}
                  <code>backend/.env</code>.
                </span>
              }
            />
          ) : null}
        </Card>

        <div className="mt-6 text-center text-xs text-slate">
          All data in this deployment is synthetic. No real customer records are used.
        </div>
      </div>
    </div>
  );
}
