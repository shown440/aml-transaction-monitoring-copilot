/**
 * The one-time password, shown once.
 *
 * The server stores only an Argon2id hash, so this string exists nowhere
 * else and no endpoint returns it again — a lost one is replaced by
 * another reset. That makes the single display the whole of the
 * handover, and the design follows from it:
 *
 * - it is a modal that must be dismissed deliberately, not a toast that
 *   disappears on its own while the administrator is looking elsewhere
 * - the password is masked until revealed, so it is not sitting in plain
 *   text on a screen somebody may be sharing
 * - closing requires ticking "I have passed this on", which is a small
 *   friction placed exactly where losing the value is expensive
 *
 * It is not a security control — anyone can tick the box without having
 * copied anything. It is there to stop an honest mistake.
 */

import { CheckCircleOutlined, EyeInvisibleOutlined, EyeOutlined } from "@ant-design/icons";
import { Alert, Button, Checkbox, Descriptions, Modal, Space, Typography } from "antd";
import { useState, type ReactNode } from "react";

import type { TemporaryPassword } from "@/shared/types/domain";
import { humanise } from "@/shared/utils/format";

interface TemporaryPasswordModalProps {
  /** `null` closes the modal. The value is the issued credential. */
  readonly issued: TemporaryPassword | null;
  readonly onClose: () => void;
}

const MASK = "••••••••••••••••";

export function TemporaryPasswordModal({
  issued,
  onClose,
}: TemporaryPasswordModalProps): ReactNode {
  const [isRevealed, setIsRevealed] = useState(false);
  const [isAcknowledged, setIsAcknowledged] = useState(false);

  const handleClose = (): void => {
    // Reset, so the next account issued starts masked and unacknowledged
    // rather than inheriting the previous handover's state.
    setIsRevealed(false);
    setIsAcknowledged(false);
    onClose();
  };

  return (
    <Modal
      open={issued !== null}
      title="One-time password issued"
      // No cancel path: there is nothing to cancel, the account already
      // exists. The only exit is acknowledging the handover.
      closable={false}
      maskClosable={false}
      keyboard={false}
      onOk={handleClose}
      okText="Done"
      okButtonProps={{ disabled: !isAcknowledged }}
      cancelButtonProps={{ style: { display: "none" } }}
      width={560}
    >
      {issued !== null ? (
        <Space direction="vertical" size="middle" className="w-full">
          <Alert
            type="warning"
            showIcon
            message="This password is shown once"
            description={
              <span>
                Only its hash is stored, and no endpoint returns it again. If it is
                lost, issue another reset. Pass it on over a channel you trust — not
                in the same message as the email address.
              </span>
            }
          />

          <Descriptions column={1} size="small" bordered>
            <Descriptions.Item label="Name">{issued.user.full_name}</Descriptions.Item>
            <Descriptions.Item label="Email">{issued.user.email}</Descriptions.Item>
            <Descriptions.Item label="Role">{humanise(issued.user.role)}</Descriptions.Item>
            <Descriptions.Item label="Temporary password">
              <Space>
                <Typography.Text
                  // `copyable` carries the real value even while masked,
                  // so an administrator can hand it over without ever
                  // putting it on screen.
                  copyable={{ text: issued.temporary_password, tooltips: ["Copy", "Copied"] }}
                  code
                  className="select-all"
                >
                  {isRevealed ? issued.temporary_password : MASK}
                </Typography.Text>
                <Button
                  type="text"
                  size="small"
                  aria-label={isRevealed ? "Hide password" : "Reveal password"}
                  icon={isRevealed ? <EyeInvisibleOutlined /> : <EyeOutlined />}
                  onClick={() => {
                    setIsRevealed((value) => !value);
                  }}
                />
              </Space>
            </Descriptions.Item>
          </Descriptions>

          <Typography.Paragraph type="secondary" className="!mb-0 text-xs">
            {issued.note !== ""
              ? issued.note
              : "The account can do nothing but change this password until its owner sets one."}
          </Typography.Paragraph>

          <Checkbox
            checked={isAcknowledged}
            onChange={(event) => {
              setIsAcknowledged(event.target.checked);
            }}
          >
            <CheckCircleOutlined /> I have copied this password and passed it on.
          </Checkbox>
        </Space>
      ) : null}
    </Modal>
  );
}
