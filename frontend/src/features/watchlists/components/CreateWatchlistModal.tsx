/**
 * Register a list the institution will screen against.
 *
 * Creating one screens nothing. The list starts enabled with no active
 * version, which is the honest state: the institution intends to screen
 * against this source and has not yet been given its names.
 *
 * The code is upper-cased as it is typed because it reaches the evidence
 * of every match it raises. `OFAC-SDN` reads the same in a filing years
 * later; `ofac sdn 2` does not, and by then the alert is already written.
 */

import { Alert, App, Form, Input, Modal, Select } from "antd";
import type { ReactNode } from "react";

import { useCreateWatchlist } from "@/features/watchlists/api/watchlists.queries";
import type { WatchlistSource } from "@/shared/types/domain";
import { validatedValues } from "@/shared/utils/forms";

const SOURCES: { readonly value: WatchlistSource; readonly label: string }[] = [
  { value: "ofac", label: "OFAC (US Treasury)" },
  { value: "un", label: "UN Security Council" },
  { value: "eu", label: "EU consolidated" },
  { value: "domestic", label: "Domestic / regulator-issued" },
  { value: "internal", label: "Internal" },
];

const CODE_PATTERN = /^[A-Z0-9][A-Z0-9_-]{1,31}$/;

interface CreateWatchlistModalProps {
  readonly open: boolean;
  readonly onClose: () => void;
}

interface CreateForm {
  readonly code: string;
  readonly name: string;
  readonly source: WatchlistSource;
  readonly description?: string;
}

export function CreateWatchlistModal({ open, onClose }: CreateWatchlistModalProps): ReactNode {
  const [form] = Form.useForm<CreateForm>();
  const { message } = App.useApp();
  const create = useCreateWatchlist();

  const submit = async (): Promise<void> => {
    const values = await validatedValues(form);
    if (values === null) return;
    try {
      const result = await create.mutateAsync({
        code: values.code,
        name: values.name,
        source: values.source,
        description: values.description ?? "",
      });
      message.success(
        `${result.watchlist.code} registered. Upload a version to give it names to screen.`,
      );
      form.resetFields();
      onClose();
    } catch (error) {
      message.error(error instanceof Error ? error.message : "The list could not be registered.");
    }
  };

  return (
    <Modal
      open={open}
      title="Register a watchlist"
      okText="Register"
      okButtonProps={{ loading: create.isPending }}
      onOk={() => {
        void submit();
      }}
      onCancel={() => {
        form.resetFields();
        onClose();
      }}
      destroyOnClose
    >
      <Alert
        type="info"
        showIcon
        className="mb-4"
        message="No names are screened until a version is activated"
        description="Registering the source and loading its contents are two acts by two people: an administrator uploads a file, a compliance officer puts it into force."
      />

      <Form form={form} layout="vertical" requiredMark initialValues={{ source: "internal" }}>
        <Form.Item
          name="code"
          label="Code"
          tooltip="Appears in the evidence of every match this list raises."
          normalize={(value: string) => value.toUpperCase()}
          rules={[
            { required: true, message: "A code is required." },
            {
              pattern: CODE_PATTERN,
              message: "Two to 32 characters: capitals, digits, hyphen or underscore.",
            },
          ]}
        >
          <Input placeholder="OFAC-SDN" />
        </Form.Item>
        <Form.Item
          name="name"
          label="Name"
          rules={[{ required: true, message: "A name is required." }]}
        >
          <Input placeholder="OFAC Specially Designated Nationals" maxLength={160} />
        </Form.Item>
        <Form.Item name="source" label="Publisher" rules={[{ required: true }]}>
          <Select options={SOURCES} />
        </Form.Item>
        <Form.Item name="description" label="Description">
          <Input.TextArea
            rows={2}
            maxLength={600}
            placeholder="Where this list comes from and how often it is refreshed"
          />
        </Form.Item>
      </Form>
    </Modal>
  );
}
