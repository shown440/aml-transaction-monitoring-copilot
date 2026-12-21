/**
 * Create an account, or change a name and role.
 *
 * One component for both because the fields are nearly the same set and
 * the error handling is identical; what differs is that the email is
 * fixed after creation (it identifies the account in every audit entry)
 * and that creating returns a password while editing does not.
 *
 * There is no password field on create, deliberately. An administrator
 * who chooses the password knows it, and nothing in the system can later
 * distinguish an action by the account's owner from one by the person who
 * set it up. A generated password that must be rotated on first use
 * closes that window.
 */

import { Alert, Form, Input, Modal, Select, Typography } from "antd";
import { useEffect, useState, type ReactNode } from "react";

import {
  useCreateUser,
  useUpdateUser,
  type CreateUserInput,
} from "@/features/users/api/users.queries";
import { emailSchema, fullNameSchema } from "@/features/users/validators/users.validators";
import { ApiError } from "@/shared/api/client";
import type { TemporaryPassword, User, UserRole } from "@/shared/types/domain";
import { USER_ROLES } from "@/shared/types/domain";
import { humanise } from "@/shared/utils/format";
import { zodRule } from "@/shared/utils/zod-rule";

interface UserFormValues {
  readonly email: string;
  readonly full_name: string;
  readonly role: UserRole;
}

interface UserFormModalProps {
  readonly isOpen: boolean;
  /** `null` creates; a user edits that user. */
  readonly editing: User | null;
  readonly onClose: () => void;
  /** Called with the issued credential so the page can show it once. */
  readonly onCreated: (issued: TemporaryPassword) => void;
}

/** The fields this form renders, for mapping server field errors onto it. */
const FORM_FIELDS: readonly (keyof UserFormValues)[] = ["email", "full_name", "role"];

const ROLE_HINTS: Record<UserRole, string> = {
  analyst: "Works the queue: reads cases, records dispositions, drafts narratives.",
  supervisor: "An analyst, plus the audit trail and review of others' work.",
  compliance_officer: "Approves filings. Maker-checker requires a second, distinct user.",
  admin: "Everything, including this screen. Grant sparingly.",
};

export function UserFormModal({
  isOpen,
  editing,
  onClose,
  onCreated,
}: UserFormModalProps): ReactNode {
  const [form] = Form.useForm<UserFormValues>();
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const createUser = useCreateUser();
  const updateUser = useUpdateUser();

  const isEditing = editing !== null;
  const isSubmitting = createUser.isPending || updateUser.isPending;

  // Reset on every open, so a cancelled create does not leave its values
  // sitting in the form the next time an edit opens it.
  useEffect(() => {
    if (!isOpen) return;
    setErrorMessage(null);
    form.setFieldsValue(
      editing !== null
        ? { email: editing.email, full_name: editing.full_name, role: editing.role }
        : { email: "", full_name: "", role: "analyst" },
    );
  }, [isOpen, editing, form]);

  /** Put the server's complaint where the user can act on it. */
  const handleFailure = (error: unknown): void => {
    if (!(error instanceof ApiError)) {
      setErrorMessage("Could not reach the server. Check your connection.");
      return;
    }

    // A 422 names its fields; those belong on the inputs, not in a banner.
    // Only the names this form actually renders are usable — a complaint
    // about a field that is not on screen has to go in the banner, or it
    // would be attached to nothing and silently lost.
    const named = error.fieldErrors.filter(
      (entry): entry is { name: keyof UserFormValues; errors: string[] } =>
        FORM_FIELDS.includes(entry.name as keyof UserFormValues),
    );
    if (named.length > 0) {
      form.setFields(named);
      return;
    }
    const unnamed = error.fieldErrors.filter(
      (entry) => !FORM_FIELDS.includes(entry.name as keyof UserFormValues),
    );
    if (unnamed.length > 0) {
      setErrorMessage(unnamed.map((entry) => `${entry.name}: ${entry.errors[0] ?? ""}`).join(" "));
      return;
    }

    // A duplicate address is a conflict whose details carry the email, so
    // it can be shown against the field that caused it.
    if (error.status === 409 && typeof error.details.email === "string") {
      form.setFields([{ name: "email", errors: [error.message] }]);
      return;
    }

    // What is left is a refusal about the account as a whole — demoting
    // the last administrator, or changing your own role.
    setErrorMessage(error.message);
  };

  const handleSubmit = async (values: UserFormValues): Promise<void> => {
    setErrorMessage(null);
    try {
      if (editing !== null) {
        await updateUser.mutateAsync({
          userId: editing.user_id,
          fullName: values.full_name,
          role: values.role,
        });
      } else {
        const input: CreateUserInput = {
          email: values.email,
          fullName: values.full_name,
          role: values.role,
        };
        onCreated(await createUser.mutateAsync(input));
      }
      onClose();
    } catch (error) {
      handleFailure(error);
    }
  };

  return (
    <Modal
      open={isOpen}
      title={isEditing ? `Edit ${editing.full_name}` : "Create a user"}
      okText={isEditing ? "Save changes" : "Create and issue a password"}
      onOk={() => {
        form.submit();
      }}
      onCancel={onClose}
      confirmLoading={isSubmitting}
      okButtonProps={{ disabled: isSubmitting }}
      destroyOnClose
    >
      {errorMessage !== null ? (
        <Alert type="error" showIcon className="mb-4" message={errorMessage} />
      ) : null}

      <Form<UserFormValues>
        form={form}
        layout="vertical"
        requiredMark={false}
        scrollToFirstError
        disabled={isSubmitting}
        onFinish={(values) => {
          void handleSubmit(values);
        }}
      >
        <Form.Item
          name="email"
          label="Email"
          rules={[{ required: true, message: "Enter an email address." }, zodRule(emailSchema)]}
          extra={
            isEditing
              ? "Fixed after creation: audit entries identify the account by address."
              : undefined
          }
        >
          <Input
            placeholder="analyst@example.com"
            autoComplete="off"
            disabled={isEditing || isSubmitting}
          />
        </Form.Item>

        <Form.Item
          name="full_name"
          label="Full name"
          rules={[{ required: true, message: "Enter a full name." }, zodRule(fullNameSchema)]}
        >
          <Input placeholder="A. Analyst" autoComplete="off" />
        </Form.Item>

        <Form.Item
          name="role"
          label="Role"
          rules={[{ required: true, message: "Pick a role." }]}
        >
          <Select<UserRole>
            options={USER_ROLES.map((role) => ({
              value: role,
              label: humanise(role),
            }))}
          />
        </Form.Item>

        <Form.Item
          noStyle
          shouldUpdate={(previous: Partial<UserFormValues>, next: Partial<UserFormValues>) =>
            previous.role !== next.role
          }
        >
          {({ getFieldValue }) => {
            const role = getFieldValue("role") as UserRole | undefined;
            return role !== undefined ? (
              <Typography.Paragraph type="secondary" className="!mb-0 text-xs">
                {ROLE_HINTS[role]}
              </Typography.Paragraph>
            ) : null;
          }}
        </Form.Item>
      </Form>
    </Modal>
  );
}
