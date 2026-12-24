/**
 * Log one response from the regulator.
 *
 * Three rules are enforced here as well as on the server, and each is
 * stated in the field it governs rather than left to a 422:
 *
 * - **`awaiting` cannot be chosen.** It is what the system sets at
 *   transmission to mean "we are still waiting", not something a
 *   regulator ever sends back. The options list excludes it.
 * - **An outcome needs a reference.** An acknowledgement or a rejection
 *   is a decision the regulator has filed under some identifier of their
 *   own, and a `CHECK` constraint refuses one without it. A query often
 *   arrives as a phone call, so there the reference is optional and the
 *   note is required instead.
 * - **Their date is theirs.** `received_at` is typed in, cannot be in the
 *   future, and cannot predate the transmission — a letter answering a
 *   filing cannot have been written before the filing was sent.
 */

import { App, Alert, DatePicker, Form, Input, Modal, Radio, Space } from "antd";
import dayjs, { type Dayjs } from "dayjs";
import utc from "dayjs/plugin/utc";
import type { ReactNode } from "react";

import { useRecordAcknowledgement } from "@/features/filings/api/filings.queries";
import {
  ACK_NOTE_MIN_LENGTH,
  ACK_REFERENCE_MAX_LENGTH,
} from "@/features/filings/constants/api-endpoints";
import type { AcknowledgementDraft, Filing } from "@/shared/types/domain";
import { validatedValues } from "@/shared/utils/forms";

// Extended here as well as in the formatting module. `dayjs.extend` is
// idempotent, and this component must not depend on some other import
// having run first for `.utc()` to exist — under test it may not have.
dayjs.extend(utc);

/** `note` on the acknowledgement row is `VARCHAR(2000)`. */
const NOTE_MAX_LENGTH = 2000;

type ResponseState = AcknowledgementDraft["state"];

/**
 * The three states a regulator can put a filing into.
 *
 * Wording is written for the person logging the letter, not borrowed from
 * the enum: "Accepted" is what an acknowledgement means to them.
 *
 * Presented as radios rather than a drop-down. Three mutually exclusive
 * outcomes, each needing a clause of explanation, read better laid out
 * than hidden behind a closed list — and the choice changes which of the
 * fields below it are required, which is a thing the person should see
 * before they open anything.
 */
const STATE_OPTIONS: readonly { readonly value: ResponseState; readonly label: string }[] = [
  { value: "acknowledged", label: "Accepted — the regulator has confirmed receipt" },
  { value: "queried", label: "Queried — they have asked for something further" },
  { value: "rejected", label: "Rejected — they have refused the filing" },
];

/** The two states the server's CHECK constraint requires a reference for. */
const REFERENCE_REQUIRED: readonly ResponseState[] = ["acknowledged", "rejected"];

interface AcknowledgementForm {
  readonly state: ResponseState;
  readonly received_at: Dayjs;
  readonly reference?: string;
  readonly note?: string;
}

interface AcknowledgementModalProps {
  readonly filing: Filing;
  readonly open: boolean;
  readonly onClose: () => void;
}

export function AcknowledgementModal({
  filing,
  open,
  onClose,
}: AcknowledgementModalProps): ReactNode {
  const [form] = Form.useForm<AcknowledgementForm>();
  const { message } = App.useApp();
  const record = useRecordAcknowledgement();
  // Watched rather than read on submit: which fields are required
  // changes with it, and the form has to say so before the person
  // presses OK.
  // Cast because antd types `useWatch` as the field's type, while before
  // the field has been touched it really does return `undefined` — and
  // which fields are required depends on telling those two apart.
  const state = Form.useWatch("state", form) as ResponseState | undefined;

  const needsReference = state !== undefined && REFERENCE_REQUIRED.includes(state);
  const submittedAt = filing.submitted_at === null ? null : dayjs.utc(filing.submitted_at);

  const submit = async (): Promise<void> => {
    const values = await validatedValues(form);
    if (values === null) return;
    try {
      await record.mutateAsync({
        filingId: filing.id,
        state: values.state,
        // Sent as UTC: the server stores an aware timestamp and compares
        // it against the stored deadline, so a local-time string here
        // would shift the deadline by the viewer's offset.
        received_at: values.received_at.utc().toISOString(),
        reference: values.reference ?? "",
        note: values.note ?? "",
      });
      message.success(`Response logged against ${filing.filing_ref}.`);
      form.resetFields();
      onClose();
    } catch (error) {
      message.error(error instanceof Error ? error.message : "The response could not be logged.");
    }
  };

  return (
    <Modal
      open={open}
      destroyOnClose
      title={`Record a regulator response to ${filing.filing_ref}`}
      okText="Log response"
      okButtonProps={{ loading: record.isPending }}
      onOk={() => {
        void submit();
      }}
      onCancel={() => {
        form.resetFields();
        onClose();
      }}
    >
      <Alert
        type="info"
        showIcon
        className="mb-4"
        message="This records something that happened elsewhere."
        description="The filing's own status does not change. A rejected filing was still submitted, and the record has to keep saying so."
      />

      <Form<AcknowledgementForm> form={form} layout="vertical" requiredMark>
        <Form.Item
          name="state"
          label="What came back"
          rules={[{ required: true, message: "Say what the regulator decided." }]}
        >
          <Radio.Group>
            <Space direction="vertical">
              {STATE_OPTIONS.map((option) => (
                <Radio key={option.value} value={option.value}>
                  {option.label}
                </Radio>
              ))}
            </Space>
          </Radio.Group>
        </Form.Item>

        <Form.Item
          name="received_at"
          label="Date on their response"
          extra="The date they gave it, not the date you are logging it. The deadline is measured against this."
          rules={[{ required: true, message: "Give the date the response carries." }]}
        >
          <DatePicker
            showTime
            className="w-full"
            disabledDate={(value: Dayjs) =>
              value.isAfter(dayjs()) || (submittedAt !== null && value.isBefore(submittedAt, "day"))
            }
          />
        </Form.Item>

        <Form.Item
          name="reference"
          label="Their reference"
          extra={
            needsReference
              ? "Required: an accepted or rejected filing has a reference of theirs."
              : "Optional for a query, which often arrives without one."
          }
          rules={[
            { required: needsReference, message: "Give the reference they quoted." },
            { max: ACK_REFERENCE_MAX_LENGTH, message: "That reference is too long to store." },
          ]}
        >
          <Input placeholder="e.g. BFIU/STR/2026/00417" />
        </Form.Item>

        <Form.Item
          name="note"
          label="What they said"
          extra={
            needsReference
              ? "Optional, but worth recording while it is in front of you."
              : "Required on a query: the question itself is the only record of what was asked."
          }
          rules={[
            {
              required: !needsReference,
              message: "Record what was asked.",
            },
            {
              min: needsReference ? 0 : ACK_NOTE_MIN_LENGTH,
              message: `A query needs at least ${String(ACK_NOTE_MIN_LENGTH)} characters of detail.`,
            },
            { max: NOTE_MAX_LENGTH, message: "That note is too long to store." },
          ]}
        >
          <Input.TextArea rows={4} showCount maxLength={NOTE_MAX_LENGTH} />
        </Form.Item>
      </Form>
    </Modal>
  );
}
