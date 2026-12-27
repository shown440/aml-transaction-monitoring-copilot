/**
 * The stored rule definitions, with the controls that change them.
 *
 * Authoring is an administrator's job, so every control here sits behind
 * a `RoleGuard`. That is UX, not security: each endpoint re-reads the
 * caller's role on every request, and someone who unhides a button gets a
 * 403 from the call behind it.
 *
 * The switch deserves a note. Turning a rule *on* applies at once; turning
 * one *off* opens a change request and the rule keeps firing until a
 * second person agrees. So the switch does not optimistically flip —
 * showing a rule as disabled while it is still in force would be the one
 * lie this screen must not tell.
 */

import { App, Button, Card, Form, Input, Modal, Space, Switch, Table, Tag, Tooltip } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useState } from "react";
import type { ReactNode } from "react";

import { useSetRuleEnabled } from "@/features/rules/api/rules.queries";
import { reasonRules } from "@/features/rules/validators/rules.validators";
import { RiskBadge } from "@/shared/components/RiskBadge";
import { RoleGuard } from "@/shared/components/RoleGuard";
import { rolesAtLeast, type RuleDefinition } from "@/shared/types/domain";
import { humanise } from "@/shared/utils/format";

interface RuleDefinitionsTableProps {
  readonly definitions: readonly RuleDefinition[];
  readonly onEdit: (definition: RuleDefinition) => void;
  readonly onHistory: (ruleId: string) => void;
}

export function RuleDefinitionsTable({
  definitions,
  onEdit,
  onHistory,
}: RuleDefinitionsTableProps): ReactNode {
  const [toggling, setToggling] = useState<RuleDefinition | null>(null);

  const columns: ColumnsType<RuleDefinition> = [
    {
      title: "Rule",
      dataIndex: "rule_id",
      width: 90,
      render: (ruleId: string, row) => (
        <Space size={4} direction="vertical">
          <span className="font-mono font-semibold">{ruleId}</span>
          {!row.is_builtin && (
            <Tag color="purple" style={{ margin: 0 }}>
              custom
            </Tag>
          )}
        </Space>
      ),
    },
    { title: "Name", dataIndex: "rule_name", width: 230 },
    {
      title: "Severity",
      dataIndex: "severity",
      width: 110,
      render: (_value, row) => <RiskBadge level={row.severity} />,
    },
    {
      title: "Score",
      dataIndex: "score",
      width: 80,
      align: "right",
      render: (score: number) => <span className="numeric-cell">+{score}</span>,
    },
    {
      title: "Version",
      dataIndex: "current_version",
      width: 90,
      align: "right",
      render: (version: number, row) => (
        <Button type="link" size="small" onClick={() => { onHistory(row.rule_id); }}>
          v{version}
        </Button>
      ),
    },
    {
      title: "Enabled",
      dataIndex: "is_enabled",
      width: 110,
      render: (enabled: boolean, row) => (
        <RoleGuard
          allowedRoles={rolesAtLeast("admin")}
          fallback={<Tag color={enabled ? "success" : "default"}>{enabled ? "on" : "off"}</Tag>}
        >
          <Tooltip
            title={
              enabled
                ? "Switching a rule off needs a second person's approval. It keeps firing until then."
                : "Switching a rule on takes effect immediately."
            }
          >
            <Switch
              size="small"
              // The tooltip explains the consequence but is not an
              // accessible name: in a table cell this switch would
              // otherwise announce itself without naming its rule.
              aria-label={`${enabled ? "Disable" : "Enable"} rule ${row.rule_id}`}
              checked={enabled}
              onChange={() => {
                setToggling(row);
              }}
            />
          </Tooltip>
        </RoleGuard>
      ),
    },
    {
      title: "",
      key: "actions",
      width: 90,
      render: (_value, row) => (
        <RoleGuard allowedRoles={rolesAtLeast("admin")} fallback={null}>
          <Button size="small" onClick={() => { onEdit(row); }}>
            Retune
          </Button>
        </RoleGuard>
      ),
    },
  ];

  return (
    <Card title="Stored definitions">
      <Table<RuleDefinition>
        rowKey="rule_id"
        dataSource={[...definitions]}
        columns={columns}
        pagination={false}
        size="middle"
        scroll={{ x: 1040 }}
        rowClassName={(row) => (row.is_enabled ? "" : "opacity-60")}
        expandable={{
          expandedRowRender: (row) => (
            <div className="flex flex-col gap-2 py-2">
              <div className="text-sm">{row.description}</div>
              <div className="text-xs text-slate">{row.regulation_ref}</div>
              <Space wrap size="small">
                {Object.entries(row.parameters).map(([key, value]) => (
                  <Tag key={key} style={{ margin: 0 }}>
                    {humanise(key)}: <span className="numeric-cell">{String(value)}</span>
                  </Tag>
                ))}
              </Space>
              <div className="text-xs text-slate">
                Template <span className="font-mono">{row.template_id}</span> — the logic is
                reviewed code with its own tests; these values are this instance&rsquo;s.
              </div>
            </div>
          ),
        }}
      />

      {toggling !== null && (
        <EnabledModal
          definition={toggling}
          onClose={() => {
            setToggling(null);
          }}
        />
      )}
    </Card>
  );
}

function EnabledModal({
  definition,
  onClose,
}: {
  readonly definition: RuleDefinition;
  readonly onClose: () => void;
}): ReactNode {
  const [form] = Form.useForm<{ reason: string }>();
  const { message } = App.useApp();
  const setEnabled = useSetRuleEnabled();
  const [banner, setBanner] = useState<string | null>(null);
  const turningOff = definition.is_enabled;

  async function submit(): Promise<void> {
    const values = await form.validateFields();
    try {
      const result = await setEnabled.mutateAsync({
        ruleId: definition.rule_id,
        enabled: !definition.is_enabled,
        reason: values.reason,
      });
      if (result.awaiting_approval) {
        message.warning(
          `${definition.rule_id} is still in force. The request is waiting for a compliance officer other than you.`,
        );
      } else {
        message.success(`${definition.rule_id} is now enabled.`);
      }
      onClose();
    } catch (error) {
      setBanner(error instanceof Error ? error.message : "Something went wrong.");
    }
  }

  return (
    <Modal
      open
      title={
        turningOff ? `Request to disable ${definition.rule_id}` : `Enable ${definition.rule_id}`
      }
      onCancel={onClose}
      onOk={() => {
        void submit();
      }}
      okText={turningOff ? "Submit for approval" : "Enable"}
      okButtonProps={{ danger: turningOff }}
      confirmLoading={setEnabled.isPending}
      destroyOnClose
    >
      <Form form={form} layout="vertical" className="mt-4">
        {banner !== null && <div className="mb-3 text-sm text-red-600">{banner}</div>}
        <p className="mb-3 text-sm text-slate">
          {turningOff
            ? "Disabling is the one change that can stop filings being raised while leaving nothing in any queue to show it. The rule keeps firing until a second person approves this."
            : "The rule's checks run again before it goes live, against the parameters it holds now."}
        </p>
        <Form.Item name="reason" label="Reason" rules={reasonRules}>
          <Input.TextArea
            rows={3}
            placeholder={
              turningOff
                ? "Superseded by R108; keeping both would double-count the same typology"
                : "Retuned and reviewed; bringing it back into the live set"
            }
          />
        </Form.Item>
      </Form>
    </Modal>
  );
}
