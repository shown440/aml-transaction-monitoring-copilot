/**
 * The three decisions a second person makes about a filing.
 *
 * One component rather than three, because the difference between them is
 * wording and one field — and three near-identical modals is how the
 * reason stops being required in one of them six months from now.
 *
 * Rejection demands a reason: the database stores it on the row and
 * refuses a blank one, because "who rejected this" is answerable from the
 * audit log and "why" is not. Approval takes an optional note. Recording
 * a transmission takes the regulator's reference, which may legitimately
 * not exist yet.
 */

import { App, Alert, Form, Input, Modal } from "antd";
import type { ReactNode } from "react";

import {
  useApproveFiling,
  useMarkSubmitted,
  useRejectFiling,
} from "@/features/filings/api/filings.queries";
import {
  ACK_REF_MAX_LENGTH,
  FILING_REASON_MAX_LENGTH,
  FILING_REASON_MIN_LENGTH,
} from "@/features/filings/constants/api-endpoints";
import type { Filing } from "@/shared/types/domain";
import { validatedValues } from "@/shared/utils/forms";

export type FilingDecision = "approve" | "reject" | "submitted";

interface FilingDecisionModalProps {
  readonly filing: Filing | null;
  readonly decision: FilingDecision | null;
  readonly onClose: () => void;
}

interface DecisionForm {
  /** Required on a rejection, optional on an approval. */
  readonly reason?: string;
  /** Only present on the "mark as transmitted" path. */
  readonly regulator_ack_ref?: string;
}

export function FilingDecisionModal({
  filing,
  decision,
  onClose,
}: FilingDecisionModalProps): ReactNode {
  const [form] = Form.useForm<DecisionForm>();
  const { message } = App.useApp();
  const approve = useApproveFiling();
  const reject = useRejectFiling();
  const markSubmitted = useMarkSubmitted();

  if (filing === null || decision === null) return null;

  const pending = approve.isPending || reject.isPending || markSubmitted.isPending;

  const submit = async (): Promise<void> => {
    const values = await validatedValues(form);
    if (values === null) return;
    try {
      if (decision === "approve") {
        await approve.mutateAsync({ filingId: filing.id, reason: values.reason ?? "" });
        message.success(`${filing.filing_ref} approved. It has not been sent anywhere yet.`);
      } else if (decision === "reject") {
        await reject.mutateAsync({ filingId: filing.id, reason: values.reason ?? "" });
        message.success(`${filing.filing_ref} sent back. A replacement can be drafted.`);
      } else {
        await markSubmitted.mutateAsync({
          filingId: filing.id,
          regulatorAckRef: values.regulator_ack_ref ?? "",
        });
        message.success(`${filing.filing_ref} recorded as transmitted.`);
      }
      form.resetFields();
      onClose();
    } catch (error) {
      message.error(error instanceof Error ? error.message : "The decision was refused.");
    }
  };

  const title =
    decision === "approve"
      ? `Approve ${filing.filing_ref}?`
      : decision === "reject"
        ? `Send ${filing.filing_ref} back?`
        : `Record ${filing.filing_ref} as transmitted?`;

  return (
    <Modal
      open
      destroyOnClose
      title={title}
      okText={
        decision === "approve" ? "Approve" : decision === "reject" ? "Send back" : "Record as sent"
      }
      okButtonProps={{ danger: decision === "reject", loading: pending }}
      onOk={() => {
        void submit();
      }}
      onCancel={() => {
        form.resetFields();
        onClose();
      }}
    >
      {decision === "approve" ? (
        <Alert
          type="warning"
          showIcon
          className="mb-4"
          message="Approving does not send anything."
          description="It records your signature as the second person. The document still has to be produced and transmitted on the regulator's own channel."
        />
      ) : null}

      {decision === "submitted" ? (
        <Alert
          type="info"
          showIcon
          className="mb-4"
          message="This records a transmission that happened elsewhere."
          description="Leave the reference blank if the regulator has not given one yet; it can be filled in when the acknowledgement arrives."
        />
      ) : null}

      <Form<DecisionForm> form={form} layout="vertical" preserve={false}>
        {decision === "submitted" ? (
          <Form.Item
            name="regulator_ack_ref"
            label="Regulator's reference"
            rules={[
              { max: ACK_REF_MAX_LENGTH, message: "Longer than the field the server stores." },
            ]}
          >
            <Input placeholder="BFIU-ACK-…" className="font-mono" />
          </Form.Item>
        ) : (
          <Form.Item
            name="reason"
            label={decision === "reject" ? "Why it is going back" : "Note (optional)"}
            rules={
              decision === "reject"
                ? [
                    {
                      required: true,
                      min: FILING_REASON_MIN_LENGTH,
                      message: `The server stores this on the filing and refuses fewer than ${String(FILING_REASON_MIN_LENGTH)} characters.`,
                    },
                  ]
                : []
            }
          >
            <Input.TextArea
              rows={3}
              maxLength={FILING_REASON_MAX_LENGTH}
              showCount
              placeholder={
                decision === "reject"
                  ? "What the drafter has to change."
                  : "What you checked before signing."
              }
            />
          </Form.Item>
        )}
      </Form>
    </Modal>
  );
}
