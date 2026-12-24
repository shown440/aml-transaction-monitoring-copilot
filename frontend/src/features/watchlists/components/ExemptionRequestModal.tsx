/**
 * Ask for one customer to be discounted against one listed name.
 *
 * The reason field is the control. An exemption is how a false positive
 * stops recurring weekly; it is also how a true positive is made to
 * disappear, and the difference between those two is entirely in what was
 * written here. The server refuses anything under eight characters, which
 * is stated in the form rather than discovered on submission.
 *
 * Scoped to one customer and one listed id. An exemption that suppressed
 * a name for everybody would be a deletion from the list wearing a
 * different name.
 */

import { Alert, App, Descriptions, Form, Input, Modal } from "antd";
import type { ReactNode } from "react";

import { useRequestExemption } from "@/features/watchlists/api/watchlists.queries";
import { EXEMPTION_REASON_MIN_LENGTH } from "@/features/watchlists/constants/api-endpoints";
import type { WatchlistMatch } from "@/shared/types/domain";
import { validatedValues } from "@/shared/utils/forms";

interface ExemptionRequestModalProps {
  readonly match: WatchlistMatch | null;
  /** Prefilled when the request comes from a case rather than a name test. */
  readonly customerId?: string | undefined;
  readonly onClose: () => void;
}

interface ExemptionForm {
  readonly customer_id: string;
  readonly reason: string;
}

export function ExemptionRequestModal({
  match,
  customerId,
  onClose,
}: ExemptionRequestModalProps): ReactNode {
  const [form] = Form.useForm<ExemptionForm>();
  const { message } = App.useApp();
  const request = useRequestExemption();

  if (match === null) return null;

  const submit = async (): Promise<void> => {
    const values = await validatedValues(form);
    if (values === null) return;
    try {
      await request.mutateAsync({
        customerId: values.customer_id.trim(),
        watchlistCode: match.watchlist,
        entryExternalId: match.listed_id,
        listedName: match.listed_name,
        reason: values.reason,
      });
      message.success("Requested. The match keeps alerting until a second person approves it.");
      form.resetFields();
      onClose();
    } catch (error) {
      message.error(error instanceof Error ? error.message : "The request was refused.");
    }
  };

  return (
    <Modal
      open
      title="Request an exemption"
      okText="Request"
      okButtonProps={{ loading: request.isPending }}
      onOk={() => {
        void submit();
      }}
      onCancel={() => {
        form.resetFields();
        onClose();
      }}
      destroyOnClose
    >
      <Descriptions size="small" column={1} bordered className="mb-4">
        <Descriptions.Item label="Listed name">{match.listed_name}</Descriptions.Item>
        <Descriptions.Item label="List">
          {match.watchlist} v{match.list_version} · {match.listed_id}
        </Descriptions.Item>
        <Descriptions.Item label="Score">
          {match.score} ({match.basis})
        </Descriptions.Item>
      </Descriptions>

      <Alert
        type="warning"
        showIcon
        className="mb-4"
        message="Write what you checked, not that you checked"
        description="This reason is what somebody reads a year from now when they ask why a sanctioned name stopped alerting for this customer. Name the evidence: the date of birth, the identity document, the address that differed."
      />

      <Form form={form} layout="vertical" requiredMark>
        <Form.Item
          name="customer_id"
          label="Customer id"
          initialValue={customerId ?? ""}
          rules={[{ required: true, message: "The exemption applies to one customer." }]}
        >
          <Input placeholder="CUST000123" disabled={customerId !== undefined} />
        </Form.Item>
        <Form.Item
          name="reason"
          label="Evidence for discounting this match"
          rules={[
            { required: true, message: "A reason is required." },
            {
              min: EXEMPTION_REASON_MIN_LENGTH,
              message: `At least ${String(EXEMPTION_REASON_MIN_LENGTH)} characters.`,
            },
            { max: 500, message: "That is too long to store." },
          ]}
        >
          <Input.TextArea
            rows={4}
            placeholder="Date of birth on the listed entry is 1971-04-18; the customer's NID and passport both show 1988-09-02"
          />
        </Form.Item>
      </Form>
    </Modal>
  );
}
