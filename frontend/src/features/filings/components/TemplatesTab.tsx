/**
 * The export templates: one per (report, format), each with a mapping.
 *
 * A template that is switched off produces nothing, and the table says
 * "not producing" rather than showing a grey switch — an obligation that
 * cannot be met in a format is a state somebody has to notice.
 *
 * Opening the editor needs the version in force, which the list endpoint
 * does not carry: a template's body is a few hundred fields and sending
 * it with every row would make this table heavy for no reason. So the
 * versions are fetched when a template is opened.
 */

import { App, Alert, Button, Form, Input, Modal, Space, Switch, Table, Tag, Tooltip } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useState } from "react";
import type { ReactNode } from "react";

import {
  useFilingFields,
  useFilingTemplates,
  useSetTemplateEnabled,
  useTemplateVersions,
} from "@/features/filings/api/filings.queries";
import { TemplateEditorDrawer } from "@/features/filings/components/TemplateEditorDrawer";
import { TemplateVersionsDrawer } from "@/features/filings/components/TemplateVersionsDrawer";
import {
  FILING_REASON_MAX_LENGTH,
  FILING_REASON_MIN_LENGTH,
} from "@/features/filings/constants/api-endpoints";
import { useAuth } from "@/features/auth/AuthProvider";
import { RoleGuard } from "@/shared/components/RoleGuard";
import { ErrorState, TableSkeleton } from "@/shared/components/states";
import { rolesAtLeast, type FilingTemplate } from "@/shared/types/domain";
import { formatDateTime } from "@/shared/utils/format";
import { validatedValues } from "@/shared/utils/forms";

export function TemplatesTab(): ReactNode {
  const templates = useFilingTemplates();
  const catalogue = useFilingFields();
  const { user } = useAuth();
  const [versionsOf, setVersionsOf] = useState<string | null>(null);
  const [editing, setEditing] = useState<FilingTemplate | null>(null);
  const [toggling, setToggling] = useState<FilingTemplate | null>(null);

  // The body the editor opens with: the version in force for the template
  // being edited. Fetched only while the editor is open.
  const editingVersions = useTemplateVersions(editing?.code);
  const activeBody =
    editingVersions.data?.versions.find((version) => version.status === "active")?.body ?? null;

  const canAuthor = user !== null && user.role === "admin";

  if (templates.isError) {
    return (
      <ErrorState
        error={templates.error}
        onRetry={() => {
          void templates.refetch();
        }}
      />
    );
  }

  const rows = templates.data?.templates ?? [];
  const notProducing = rows.filter((row) => !row.is_enabled || row.current_version === 0);

  const columns: ColumnsType<FilingTemplate> = [
    {
      title: "Template",
      dataIndex: "code",
      width: 170,
      render: (code: string, row) => (
        <Space direction="vertical" size={2}>
          <span className="font-mono font-semibold">{code}</span>
          <span className="text-muted text-xs">{row.name}</span>
        </Space>
      ),
    },
    {
      title: "Report",
      dataIndex: "filing_type",
      width: 90,
      render: (value: string) => <Tag>{value.toUpperCase()}</Tag>,
    },
    {
      title: "Format",
      dataIndex: "export_format",
      width: 90,
      render: (value: string) => <Tag color="blue">{value.toUpperCase()}</Tag>,
    },
    {
      title: "In force",
      dataIndex: "current_version",
      width: 140,
      render: (version: number, row) =>
        version === 0 ? (
          <Tooltip title="Registered, but no version has been put in force — this template produces nothing.">
            <Tag color="orange">not producing</Tag>
          </Tooltip>
        ) : (
          <Button
            type="link"
            size="small"
            onClick={() => {
              setVersionsOf(row.code);
            }}
          >
            v{version}
          </Button>
        ),
    },
    {
      title: "In use",
      dataIndex: "is_enabled",
      width: 100,
      align: "center",
      render: (enabled: boolean, row) => (
        <RoleGuard
          allowedRoles={rolesAtLeast("compliance_officer")}
          fallback={<Tag color={enabled ? "green" : "red"}>{enabled ? "yes" : "no"}</Tag>}
        >
          <Switch
            checked={enabled}
            onChange={() => {
              setToggling(row);
            }}
          />
        </RoleGuard>
      ),
    },
    {
      title: "Updated",
      dataIndex: "updated_at",
      width: 180,
      render: (value: string) => <span className="text-muted">{formatDateTime(value)}</span>,
    },
    {
      title: "",
      key: "actions",
      width: 200,
      render: (_value, row) => (
        <Space size={4}>
          <Button
            size="small"
            onClick={() => {
              setVersionsOf(row.code);
            }}
          >
            Versions
          </Button>
          <Button
            size="small"
            type="primary"
            onClick={() => {
              setEditing(row);
            }}
          >
            {canAuthor ? "Edit mapping" : "View mapping"}
          </Button>
        </Space>
      ),
    },
  ];

  return (
    <Space direction="vertical" size="middle" className="w-full">
      {notProducing.length > 0 ? (
        <Alert
          type="warning"
          showIcon
          message={`${String(notProducing.length)} template${notProducing.length === 1 ? "" : "s"} cannot produce a document.`}
          description={`Affected: ${notProducing.map((row) => row.code).join(", ")}. Either it is out of use, or no version has been put in force. An export in that format will be refused.`}
        />
      ) : null}

      <Alert
        type="info"
        showIcon
        message="A template says which field goes where. It carries no logic."
        description="Editing one authors a pending version; a second person puts it into force, and the version that produced any document stays named on that document for good."
      />

      {templates.isPending ? (
        <TableSkeleton />
      ) : (
        <Table<FilingTemplate>
          rowKey="id"
          size="small"
          columns={columns}
          dataSource={[...rows]}
          pagination={false}
        />
      )}

      <TemplateVersionsDrawer
        code={versionsOf}
        onClose={() => {
          setVersionsOf(null);
        }}
      />

      {editing !== null && (activeBody !== null || editingVersions.isFetched) ? (
        <TemplateEditorDrawer
          template={editing}
          body={activeBody}
          catalogue={catalogue.data}
          canAuthor={canAuthor}
          onClose={() => {
            setEditing(null);
          }}
        />
      ) : null}

      <ToggleTemplateModal
        template={toggling}
        onClose={() => {
          setToggling(null);
        }}
      />
    </Space>
  );
}

/**
 * Confirms putting a template in or out of use, with the reason.
 *
 * Out of use is the stronger direction: a regulator's deadline does not
 * move because a template was suspended, so the reason recorded here is
 * what explains a filing that went out in one format and not another.
 */
function ToggleTemplateModal({
  template,
  onClose,
}: {
  readonly template: FilingTemplate | null;
  readonly onClose: () => void;
}): ReactNode {
  const [form] = Form.useForm<{ reason: string }>();
  const { message } = App.useApp();
  const setEnabled = useSetTemplateEnabled();

  if (template === null) return null;
  const turningOff = template.is_enabled;

  const submit = async (): Promise<void> => {
    const values = await validatedValues(form);
    if (values === null) return;
    try {
      await setEnabled.mutateAsync({
        code: template.code,
        enabled: !template.is_enabled,
        reason: values.reason,
      });
      message.success(
        turningOff
          ? `${template.code} will not produce documents until it is put back in use.`
          : `${template.code} is producing documents again.`,
      );
      form.resetFields();
      onClose();
    } catch (error) {
      message.error(error instanceof Error ? error.message : "The change was refused.");
    }
  };

  return (
    <Modal
      open
      destroyOnClose
      title={turningOff ? `Take ${template.code} out of use?` : `Put ${template.code} back in use?`}
      okText={turningOff ? "Take out of use" : "Put back in use"}
      okButtonProps={{ danger: turningOff, loading: setEnabled.isPending }}
      onOk={() => {
        void submit();
      }}
      onCancel={() => {
        form.resetFields();
        onClose();
      }}
    >
      {turningOff ? (
        <p>
          Every export in this format will be refused while it is out of use. Documents already
          produced are unaffected.
        </p>
      ) : (
        <p>Exports in this format will be produced from the version currently in force.</p>
      )}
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
            placeholder={turningOff ? "Why it is being suspended." : "What was resolved."}
          />
        </Form.Item>
      </Form>
    </Modal>
  );
}
