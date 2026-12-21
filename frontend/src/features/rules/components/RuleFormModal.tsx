/**
 * Create a rule from a template, or retune one that exists.
 *
 * The form is built from the server's template description — each
 * parameter's label, kind, bounds, unit and help text come from the same
 * `ParamSpec` the server validates against. A second copy of those limits
 * here would drift the first time one changed, and the administrator
 * would then be told a value is fine right up until it is refused.
 *
 * Two things this screen is careful about:
 *
 * **It never converts money to a number.** Values travel as the exact
 * decimal strings they were typed as. `parseFloat` on a threshold is how
 * a reporting limit quietly becomes 999999.99999.
 *
 * **It does not claim a change took effect.** A loosening is staged for a
 * second person, and the modal reports what the server said happened
 * rather than assuming the submission succeeded in the sense the
 * administrator intended.
 */

import { Alert, Form, Input, Modal, Select, Space, Tag, Typography } from "antd";
import { useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";

import {
  useBacktestRule,
  useCreateRule,
  useUpdateRule,
  type RuleParameterValues,
} from "@/features/rules/api/rules.queries";
import { CheckReportPanel } from "@/features/rules/components/CheckReportPanel";
import {
  parameterRules,
  reasonRules,
  toSubmittedValue,
  wouldLoosen,
} from "@/features/rules/validators/rules.validators";
import type {
  CheckReport,
  RuleDefinition,
  RuleParameterSpec,
  RuleTemplate,
} from "@/shared/types/domain";
import { ApiError } from "@/shared/api/client";

interface RuleFormModalProps {
  readonly open: boolean;
  readonly templates: readonly RuleTemplate[];
  /** Absent when creating; the rule being retuned when editing. */
  readonly definition?: RuleDefinition | undefined;
  readonly onClose: () => void;
}

interface FormValues {
  readonly template_id: string;
  readonly rule_name: string;
  readonly description: string;
  readonly regulation_ref: string;
  readonly reason: string;
  readonly [parameter: string]: string | undefined;
}

export function RuleFormModal({
  open,
  templates,
  definition,
  onClose,
}: RuleFormModalProps): ReactNode {
  const [form] = Form.useForm<FormValues>();
  const isEdit = definition !== undefined;

  const [templateId, setTemplateId] = useState<string>(
    definition?.template_id ?? templates[0]?.template_id ?? "",
  );
  const [report, setReport] = useState<CheckReport | null>(null);
  const [banner, setBanner] = useState<string | null>(null);

  const createRule = useCreateRule();
  const updateRule = useUpdateRule();
  const backtest = useBacktestRule();

  const template = useMemo(
    () => templates.find((row) => row.template_id === templateId),
    [templates, templateId],
  );

  // Reset whenever the modal opens, so a previous rule's values and a
  // previous backtest never bleed into the next one.
  useEffect(() => {
    if (!open) return;
    setReport(null);
    setBanner(null);
    const nextTemplate = definition?.template_id ?? templates[0]?.template_id ?? "";
    setTemplateId(nextTemplate);
    form.setFieldsValue({
      template_id: nextTemplate,
      rule_name: definition?.rule_name ?? "",
      description: definition?.description ?? "",
      regulation_ref: definition?.regulation_ref ?? "",
      reason: "",
      ...parameterDefaults(templates, nextTemplate, definition),
    } as FormValues);
  }, [open, definition, templates, form]);

  const specs = template?.parameters ?? [];

  /**
   * Which edits would reduce detection, from the declared direction.
   *
   * `isEdit` is an alias for `definition !== undefined`, which TypeScript
   * narrows through — so `definition` is known to be present after the
   * early return and needs no further guard.
   */
  function stagedWarnings(values: FormValues): readonly string[] {
    if (!isEdit) return [];
    return specs
      .filter((spec) => {
        const before = definition.parameters[spec.name];
        const after = values[spec.name];
        if (before === undefined || after === undefined) return false;
        return wouldLoosen(spec, String(before), String(after));
      })
      .map((spec) => spec.label);
  }

  async function runBacktest(): Promise<void> {
    const values = await form.validateFields([
      "template_id",
      ...specs.map((spec) => spec.name),
    ]);
    setBanner(null);
    try {
      const result = await backtest.mutateAsync({
        templateId,
        parameters: collectParameters(specs, values),
      });
      setReport(result);
    } catch (error) {
      setReport(null);
      setBanner(messageFor(error));
    }
  }

  async function submit(): Promise<void> {
    const values = await form.validateFields();
    setBanner(null);
    const parameters = collectParameters(specs, values);

    try {
      if (isEdit) {
        const result = await updateRule.mutateAsync({
          ruleId: definition.rule_id,
          parameters,
          ruleName: values.rule_name,
          description: values.description,
          regulationRef: values.regulation_ref,
          reason: values.reason,
        });
        // The server decides whether this applied or was staged. Reporting
        // the wrong one would have an administrator quoting a threshold
        // that is not in force.
        if (result.awaiting_approval) {
          setReport(result.check_report ?? null);
          setBanner(
            "Submitted for approval. This change reduces detection, so it takes effect only once a compliance officer other than you approves it. Nothing has changed yet.",
          );
          return;
        }
      } else {
        await createRule.mutateAsync({
          templateId,
          ruleName: values.rule_name,
          description: values.description,
          regulationRef: values.regulation_ref,
          parameters,
          reason: values.reason,
        });
      }
      onClose();
    } catch (error) {
      setBanner(messageFor(error));
      const failed = failedChecks(error);
      if (failed !== null) setReport(failed);
    }
  }

  const pending = createRule.isPending || updateRule.isPending;

  return (
    <Modal
      open={open}
      title={isEdit ? `Retune ${definition.rule_id}` : "Create a rule from a template"}
      onCancel={onClose}
      onOk={() => {
        void submit();
      }}
      okText={isEdit ? "Submit change" : "Create rule"}
      confirmLoading={pending}
      width={760}
      destroyOnClose
      maskClosable={false}
    >
      <Form<FormValues> form={form} layout="vertical" requiredMark className="mt-4">
        {banner !== null && (
          <Alert type="info" showIcon message={banner} className="mb-4" closable />
        )}

        <Form.Item
          name="template_id"
          label="Template"
          rules={[{ required: true, message: "Choose a template." }]}
          extra={
            isEdit
              ? "A rule's template is fixed: the logic is reviewed code, and swapping it would make the version history describe two different rules."
              : "The logic that decides. You supply this instance's parameters; the code stays reviewed and unit-tested."
          }
        >
          <Select
            disabled={isEdit}
            options={templates.map((row) => ({
              value: row.template_id,
              label: `${row.rule_name} — ${row.template_id}`,
            }))}
            onChange={(value: string) => {
              setTemplateId(value);
              setReport(null);
              form.setFieldsValue(parameterDefaults(templates, value, undefined) as FormValues);
            }}
          />
        </Form.Item>

        {template !== undefined && (
          <Space size="small" wrap className="mb-4">
            <Tag color="blue">{template.severity}</Tag>
            <Tag>{template.typology}</Tag>
            <Typography.Text type="secondary" className="text-xs">
              {template.description}
            </Typography.Text>
          </Space>
        )}

        <Form.Item
          name="rule_name"
          label="Name"
          rules={[
            { required: true, message: "Give the rule a name an analyst will recognise." },
            { max: 160, message: "At most 160 characters." },
          ]}
        >
          <Input placeholder="Cash deposits at or above the local limit" />
        </Form.Item>

        <Form.Item name="description" label="Description" rules={[{ max: 600 }]}>
          <Input.TextArea
            rows={2}
            placeholder="What this rule looks for, in a sentence an analyst can read on an alert."
          />
        </Form.Item>

        <Form.Item
          name="regulation_ref"
          label="Regulation reference"
          rules={[{ max: 240 }]}
          extra="The citation an auditor follows from an alert back to the rule. Left blank, the template's own reference is used."
        >
          <Input placeholder="BFIU Circular — Cash Transaction Report (CTR)" />
        </Form.Item>

        {specs.map((spec) => (
          <Form.Item
            key={spec.name}
            name={spec.name}
            label={spec.label}
            rules={parameterRules(spec)}
            extra={extraFor(spec)}
          >
            <Input
              addonAfter={spec.unit === "" ? undefined : spec.unit}
              inputMode={spec.kind === "country_list" ? "text" : "decimal"}
            />
          </Form.Item>
        ))}

        <Form.Item
          noStyle
          shouldUpdate={(previous: Partial<FormValues>, next: Partial<FormValues>) =>
            specs.some((spec) => previous[spec.name] !== next[spec.name])
          }
        >
          {() => {
            const warnings = stagedWarnings(form.getFieldsValue());
            if (warnings.length === 0) return null;
            return (
              <Alert
                type="warning"
                showIcon
                className="mb-4"
                message="This change reduces detection"
                description={`${warnings.join(", ")} would move in the direction that produces fewer alerts, so the change will be held for a second person to approve. Tightening applies immediately; loosening does not.`}
              />
            );
          }}
        </Form.Item>

        <Form.Item
          name="reason"
          label="Reason"
          rules={reasonRules}
          extra="Recorded in the audit trail. “Who changed this” is answerable without it; “why” is not, and that is the question asked later."
        >
          <Input.TextArea rows={2} placeholder="Board approved a tighter local limit on 2026-12-01" />
        </Form.Item>

        <Space className="mb-3">
          <Typography.Link
            onClick={() => {
              void runBacktest();
            }}
          >
            {backtest.isPending ? "Running checks…" : "Preview the checks and backtest"}
          </Typography.Link>
          <Typography.Text type="secondary" className="text-xs">
            Stores nothing. Same code path as the check that gates the save.
          </Typography.Text>
        </Space>

        {report !== null && <CheckReportPanel report={report} />}
      </Form>
    </Modal>
  );
}

// ── Helpers ──────────────────────────────────────────────────────────

function extraFor(spec: RuleParameterSpec): string {
  const bounds: string[] = [];
  if (spec.minimum !== null) bounds.push(`min ${spec.minimum}`);
  if (spec.maximum !== null) bounds.push(`max ${spec.maximum}`);
  const range = bounds.length > 0 ? ` (${bounds.join(", ")})` : "";
  const direction =
    spec.direction === "higher_is_looser"
      ? "Raising this reduces detection."
      : "Lowering this reduces detection.";
  return `${spec.help_text}${range} ${direction}`.trim();
}

function parameterDefaults(
  templates: readonly RuleTemplate[],
  templateId: string,
  definition: RuleDefinition | undefined,
): Record<string, string> {
  const template = templates.find((row) => row.template_id === templateId);
  if (template === undefined) return {};
  return Object.fromEntries(
    template.parameters.map((spec) => [
      spec.name,
      String(definition?.parameters[spec.name] ?? spec.current ?? ""),
    ]),
  );
}

function collectParameters(
  specs: readonly RuleParameterSpec[],
  values: FormValues,
): RuleParameterValues {
  return Object.fromEntries(
    specs.map((spec) => [spec.name, toSubmittedValue(spec, values[spec.name])]),
  );
}

/** A refused save carries the failed report; show it rather than hide it. */
function failedChecks(error: unknown): CheckReport | null {
  if (!(error instanceof ApiError)) return null;
  const details = error.details as { check_report?: CheckReport } | undefined;
  return details?.check_report ?? null;
}

function messageFor(error: unknown): string {
  return error instanceof Error ? error.message : "Something went wrong.";
}
