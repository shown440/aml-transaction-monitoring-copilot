/**
 * Draft a CTR or an STR on an alert.
 *
 * The narrative box is left empty on purpose. Empty means "use the
 * alert's approved narrative", which is the normal case and the one with
 * a guardrail behind it; typing here replaces the model's draft with the
 * analyst's own words, and the response says which of the two the
 * approver will be reading.
 *
 * A CTR on an alert that never breached the cash threshold is refused by
 * the service *and* by a database constraint. The note below says so
 * rather than the form trying to work it out: this modal does not have
 * the alert in front of it, and guessing would mean either a wrong
 * refusal or a false reassurance.
 */

import { App, Alert, Form, Input, Modal, Radio } from "antd";
import type { ReactNode } from "react";

import { useDraftFiling } from "@/features/filings/api/filings.queries";
import type { FilingType } from "@/shared/types/domain";
import { validatedValues } from "@/shared/utils/forms";

interface DraftFilingModalProps {
  readonly open: boolean;
  readonly onClose: () => void;
  /** Opens the new filing, so the drafter reads what they just created. */
  readonly onDrafted: (filingId: string) => void;
  /** Pre-filled when drafting from an alert. */
  readonly alertId?: string | undefined;
}

interface DraftForm {
  readonly alert_id: string;
  readonly filing_type: FilingType;
  readonly narrative_text: string;
}

export function DraftFilingModal({
  open,
  onClose,
  onDrafted,
  alertId,
}: DraftFilingModalProps): ReactNode {
  const [form] = Form.useForm<DraftForm>();
  const { message } = App.useApp();
  const draft = useDraftFiling();

  const submit = async (): Promise<void> => {
    const values = await validatedValues(form);
    if (values === null) return;
    try {
      const result = await draft.mutateAsync({
        alertId: values.alert_id.trim(),
        filingType: values.filing_type,
        narrativeText: values.narrative_text,
      });
      message.success(
        result.narrative_from_model
          ? `${result.filing.filing_ref} drafted from the model's narrative.`
          : `${result.filing.filing_ref} drafted from the text you supplied.`,
      );
      form.resetFields();
      onClose();
      onDrafted(result.filing.id);
    } catch (error) {
      message.error(error instanceof Error ? error.message : "The filing was refused.");
    }
  };

  return (
    <Modal
      open={open}
      title="Draft a filing"
      okText="Draft"
      destroyOnClose
      okButtonProps={{ loading: draft.isPending }}
      onOk={() => {
        void submit();
      }}
      onCancel={() => {
        form.resetFields();
        onClose();
      }}
    >
      <Form<DraftForm>
        form={form}
        layout="vertical"
        preserve={false}
        initialValues={{ alert_id: alertId ?? "", filing_type: "str", narrative_text: "" }}
      >
        <Form.Item
          name="alert_id"
          label="Alert"
          rules={[{ required: true, message: "A filing is always about one alert." }]}
        >
          <Input placeholder="ALT…" className="font-mono" disabled={alertId !== undefined} />
        </Form.Item>

        <Form.Item name="filing_type" label="Report">
          <Radio.Group
            options={[
              { value: "str", label: "STR — suspicious" },
              { value: "ctr", label: "CTR — threshold" },
            ]}
            optionType="button"
          />
        </Form.Item>

        <Alert
          type="info"
          showIcon
          className="mb-4"
          message="A CTR is only available where the threshold was actually breached."
          description="A threshold breach is reportable without being suspicious, and suspicion is reportable without a breach. An alert that never fired the threshold rule cannot carry a CTR, and the server refuses one."
        />

        <Form.Item
          name="narrative_text"
          label="Narrative"
          extra="Leave this empty to file the alert's approved narrative. Anything typed here replaces it, and the approver is told which they are reading."
        >
          <Input.TextArea rows={5} placeholder="Leave empty to use the approved narrative." />
        </Form.Item>
      </Form>
    </Modal>
  );
}
