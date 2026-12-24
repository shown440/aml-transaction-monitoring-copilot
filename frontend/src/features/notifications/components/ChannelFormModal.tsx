/**
 * The form for creating or editing a destination.
 *
 * Three decisions show up directly in what this renders.
 *
 * **A secret field is never pre-filled, and says so.** The API does not
 * return a stored secret, so the field starts empty on an edit with the
 * help text "leave blank to keep the current one". Rendering a row of
 * dots would imply the value is known to this screen, and the first
 * person to clear those dots would be surprised to find the secret
 * unchanged.
 *
 * **The kind is fixed after creation.** The backend refuses a change,
 * because an existing channel's delivery history describes the old
 * destination. The select is disabled on edit rather than hidden, so the
 * reason is visible rather than mysterious.
 *
 * **The event checkboxes come from the server.** `GET
 * /notifications/events` publishes the vocabulary with its labels; a
 * hard-coded list here would drift the first time an event is added.
 */

import { Alert, Checkbox, Form, Input, InputNumber, Modal, Select } from "antd";
import type { ReactNode } from "react";

import {
  useNotificationEvents,
  useCreateChannel,
  useUpdateChannel,
} from "@/features/notifications/api/notifications.queries";
import type {
  ChannelKind,
  NotificationChannel,
  NotificationChannelDraft,
} from "@/shared/types/domain";
import { validatedValues } from "@/shared/utils/forms";

interface ChannelFormModalProps {
  readonly open: boolean;
  /** `null` creates; a channel edits that channel. */
  readonly channel: NotificationChannel | null;
  readonly onClose: () => void;
  readonly onSaved: (channel: NotificationChannel, created: boolean) => void;
}

interface ChannelForm {
  readonly name: string;
  readonly kind: ChannelKind;
  readonly events: string[];
  readonly url?: string;
  readonly secret?: string;
  readonly host?: string;
  readonly port?: number;
  readonly transport?: "none" | "starttls" | "tls";
  readonly username?: string;
  readonly password?: string;
  readonly sender?: string;
  readonly recipients?: string;
}

/** Turn the form's flat fields into the request body the API expects. */
function draftFrom(values: ChannelForm): NotificationChannelDraft {
  if (values.kind === "webhook") {
    return {
      name: values.name,
      kind: "webhook",
      events: values.events,
      config: {
        url: values.url ?? "",
        // Omitted when blank, which the backend reads as "keep the
        // existing secret". Sending an empty string would clear it.
        ...(values.secret ? { secret: values.secret } : {}),
      },
    };
  }
  return {
    name: values.name,
    kind: "email",
    events: values.events,
    config: {
      host: values.host ?? "",
      port: values.port ?? 25,
      // One radio, two booleans: implicit TLS and STARTTLS are mutually
      // exclusive, and the backend refuses both at once. A single choice
      // cannot express the contradiction in the first place.
      use_tls: values.transport === "tls",
      use_starttls: values.transport === "starttls",
      ...(values.username ? { username: values.username } : {}),
      ...(values.password ? { password: values.password } : {}),
      ...(values.sender ? { sender: values.sender } : {}),
      recipients: (values.recipients ?? "")
        .split(/[,\n]/)
        .map((address) => address.trim())
        .filter(Boolean),
    },
  };
}

function initialValues(channel: NotificationChannel | null): Partial<ChannelForm> {
  if (channel === null) {
    return { kind: "webhook", events: [], port: 1025, transport: "none" };
  }
  const config = channel.config;
  // Each optional field is spread in only when it has a value. Under
  // `exactOptionalPropertyTypes` an explicit `url: undefined` is not the
  // same as an absent `url`, and antd's `initialValues` wants the latter
  // — otherwise the field is "set to undefined", which resets differently.
  return {
    name: channel.name,
    kind: channel.kind,
    events: [...channel.events],
    port: config.port ?? 25,
    transport: config.use_tls ? "tls" : config.use_starttls ? "starttls" : "none",
    recipients: (config.recipients ?? []).join(", "),
    ...(config.url === undefined ? {} : { url: config.url }),
    ...(config.host === undefined ? {} : { host: config.host }),
    ...(config.username === undefined ? {} : { username: config.username }),
    ...(config.sender === undefined ? {} : { sender: config.sender }),
  };
}

export function ChannelFormModal({
  open,
  channel,
  onClose,
  onSaved,
}: ChannelFormModalProps): ReactNode {
  const [form] = Form.useForm<ChannelForm>();
  const events = useNotificationEvents();
  const create = useCreateChannel();
  const update = useUpdateChannel();
  // antd types `useWatch` as returning the field's type, but it returns
  // `undefined` on the first render, before the form instance is
  // connected. The cast states what actually happens; without it the
  // fallback below reads as unreachable and the lint rule says so.
  const watched = Form.useWatch("kind", form) as ChannelKind | undefined;
  const fallbackKind: ChannelKind = channel === null ? "webhook" : channel.kind;
  const kind: ChannelKind = watched ?? fallbackKind;

  const submit = async (): Promise<void> => {
    const values = await validatedValues(form);
    if (values === null) {
      return;
    }
    const draft = draftFrom(values);
    const saved =
      channel === null
        ? await create.mutateAsync(draft)
        : await update.mutateAsync({ channelId: channel.id, draft });
    onSaved(saved, channel === null);
    onClose();
  };

  return (
    <Modal
      open={open}
      title={channel === null ? "Configure a destination" : `Edit ${channel.name}`}
      okText="Save"
      onOk={() => void submit()}
      onCancel={onClose}
      confirmLoading={create.isPending || update.isPending}
      destroyOnClose
      width={640}
    >
      {channel === null && (
        <Alert
          type="info"
          showIcon
          className="mb-4"
          message="A new destination starts switched off"
          description="Save it, send a test, then enable it. Credentials that have not been
            proven are the ones that page the wrong people."
        />
      )}
      <Form form={form} layout="vertical" initialValues={initialValues(channel)} preserve={false}>
        <Form.Item
          name="name"
          label="Name"
          rules={[{ required: true, max: 80, message: "A channel needs a name." }]}
        >
          <Input placeholder="SOC webhook" />
        </Form.Item>

        <Form.Item name="kind" label="Kind" rules={[{ required: true }]}>
          <Select
            disabled={channel !== null}
            options={[
              { value: "webhook", label: "Webhook (HTTP POST)" },
              { value: "email", label: "Email (SMTP)" },
            ]}
          />
        </Form.Item>
        {channel !== null && (
          <p className="-mt-3 mb-4 text-xs text-slate-500">
            The kind cannot change: this channel&apos;s delivery history describes the destination
            it already has. Create a new channel instead.
          </p>
        )}

        <Form.Item
          name="events"
          label="Notify about"
          rules={[{ required: true, message: "Subscribe to at least one event." }]}
        >
          <Checkbox.Group
            className="flex flex-col gap-2"
            options={(events.data?.events ?? []).map((option) => ({
              value: option.event,
              label: option.label,
            }))}
          />
        </Form.Item>

        {kind === "webhook" ? (
          <>
            <Form.Item
              name="url"
              label="URL"
              rules={[{ required: true, message: "A webhook needs a URL." }]}
            >
              <Input placeholder="https://hooks.example.com/aml" />
            </Form.Item>
            <Form.Item
              name="secret"
              label="Signing secret"
              extra={
                channel?.has_secret === true
                  ? "A secret is stored. Leave blank to keep it, or type a new one to replace it."
                  : "Optional. With one set, every request carries an HMAC-SHA256 signature over the timestamp and body."
              }
            >
              <Input.Password autoComplete="new-password" placeholder="" />
            </Form.Item>
          </>
        ) : (
          <>
            <Form.Item
              name="host"
              label="SMTP host"
              rules={[{ required: true, message: "An email channel needs an SMTP host." }]}
            >
              <Input placeholder="mailhog" />
            </Form.Item>
            <Form.Item name="port" label="Port" rules={[{ required: true }]}>
              <InputNumber min={1} max={65535} className="w-full" />
            </Form.Item>
            <Form.Item name="transport" label="Transport security">
              <Select
                options={[
                  { value: "none", label: "None (a local relay or a test sink)" },
                  { value: "starttls", label: "STARTTLS (usually port 587)" },
                  { value: "tls", label: "Implicit TLS (usually port 465)" },
                ]}
              />
            </Form.Item>
            <Form.Item name="username" label="Username">
              <Input autoComplete="off" />
            </Form.Item>
            <Form.Item
              name="password"
              label="Password"
              extra={
                channel?.has_password === true
                  ? "A password is stored. Leave blank to keep it, or type a new one to replace it."
                  : "Stored encrypted. It is never returned by the API, not even to an administrator."
              }
            >
              <Input.Password autoComplete="new-password" />
            </Form.Item>
            <Form.Item name="sender" label="From address">
              <Input placeholder="aml-copilot@example.com" />
            </Form.Item>
            <Form.Item
              name="recipients"
              label="Recipients"
              rules={[
                { required: true, message: "An email channel needs at least one recipient." },
              ]}
              extra="Comma separated. Each message states that it carries no case detail."
            >
              <Input.TextArea rows={2} placeholder="compliance@example.com, soc@example.com" />
            </Form.Item>
          </>
        )}
      </Form>
    </Modal>
  );
}
