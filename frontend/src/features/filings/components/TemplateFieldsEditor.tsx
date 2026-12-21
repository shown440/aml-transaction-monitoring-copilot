/**
 * One section of a template: its fields, in order.
 *
 * Edited in place rather than through a per-field modal. A template is
 * read as a sequence — this element, then that one — and an author moving
 * a field up has to see what it moves above.
 *
 * The source picker offers only the catalogue for *this* section's scope.
 * A transaction field in the header has no single value to resolve to, so
 * the server refuses it; offering it here and refusing it on save would
 * teach the author nothing.
 *
 * Nothing here validates. Validation is the server's, it returns every
 * problem at once, and a second copy of those rules in the browser is a
 * second thing to keep in step with the renderer.
 */

import { DeleteOutlined, DownOutlined, PlusOutlined, UpOutlined } from "@ant-design/icons";
import { Button, Input, Select, Space, Switch, Table, Tooltip } from "antd";
import type { ColumnsType } from "antd/es/table";
import type { ReactNode } from "react";

import { LITERAL_SOURCE } from "@/features/filings/constants/api-endpoints";
import type { FieldTransform, FilingFieldDescriptor, TemplateField } from "@/shared/types/domain";

interface TemplateFieldsEditorProps {
  readonly fields: readonly TemplateField[];
  readonly catalogue: readonly FilingFieldDescriptor[];
  /** The served literal source name; the constant is only a fallback. */
  readonly literalSource: string;
  readonly disabled: boolean;
  readonly onChange: (fields: readonly TemplateField[]) => void;
}

const TRANSFORMS: readonly { value: FieldTransform; label: string }[] = [
  { value: "none", label: "as stored" },
  { value: "upper", label: "UPPERCASE" },
  { value: "date", label: "date only" },
  { value: "datetime", label: "date and time" },
  { value: "money_grouped", label: "1,234.56 (PDF only)" },
  { value: "truncate_200", label: "first 200 characters" },
  { value: "one_line", label: "one line" },
];

const BLANK_FIELD: TemplateField = {
  key: "",
  label: "",
  source: "",
  literal: "",
  transform: "none",
  required: false,
};

export function TemplateFieldsEditor({
  fields,
  catalogue,
  literalSource,
  disabled,
  onChange,
}: TemplateFieldsEditorProps): ReactNode {
  const replace = (index: number, patch: Partial<TemplateField>): void => {
    onChange(
      fields.map((field, position) => (position === index ? { ...field, ...patch } : field)),
    );
  };

  const move = (index: number, offset: number): void => {
    const target = index + offset;
    if (target < 0 || target >= fields.length) return;
    const next = [...fields];
    const [moved] = next.splice(index, 1);
    if (moved === undefined) return;
    next.splice(target, 0, moved);
    onChange(next);
  };

  const sourceOptions = [
    {
      label: "A fixed value",
      options: [{ value: literalSource, label: "literal — a constant you type" }],
    },
    {
      label: "From the record",
      options: catalogue.map((entry) => ({
        value: entry.key,
        label: `${entry.key} — ${entry.label}`,
      })),
    },
  ];

  const columns: ColumnsType<TemplateField> = [
    {
      title: "Element / column",
      dataIndex: "key",
      width: 190,
      render: (value: string, _row, index) => (
        <Input
          size="small"
          value={value}
          disabled={disabled}
          placeholder="element_name"
          className="font-mono"
          onChange={(event) => {
            replace(index, { key: event.target.value });
          }}
        />
      ),
    },
    {
      title: "Label",
      dataIndex: "label",
      width: 180,
      render: (value: string, _row, index) => (
        <Input
          size="small"
          value={value}
          disabled={disabled}
          placeholder="What a reader sees"
          onChange={(event) => {
            replace(index, { label: event.target.value });
          }}
        />
      ),
    },
    {
      title: "Value",
      dataIndex: "source",
      width: 300,
      render: (value: string, row, index) => (
        <Space direction="vertical" size={2} className="w-full">
          <Select
            size="small"
            showSearch
            className="w-full"
            // `null`, not `undefined`: with exactOptionalPropertyTypes
            // antd's Select types the cleared value as null.
            value={value === "" ? null : value}
            disabled={disabled}
            placeholder="Choose a field"
            options={sourceOptions}
            optionFilterProp="label"
            onChange={(next: string) => {
              replace(index, { source: next });
            }}
          />
          {row.source === literalSource || row.source === LITERAL_SOURCE ? (
            <Input
              size="small"
              value={row.literal}
              disabled={disabled}
              placeholder="The constant to write"
              onChange={(event) => {
                replace(index, { literal: event.target.value });
              }}
            />
          ) : null}
        </Space>
      ),
    },
    {
      title: "Format",
      dataIndex: "transform",
      width: 170,
      render: (value: FieldTransform, _row, index) => (
        <Select<FieldTransform>
          size="small"
          className="w-full"
          value={value}
          disabled={disabled}
          options={[...TRANSFORMS]}
          onChange={(next) => {
            replace(index, { transform: next });
          }}
        />
      ),
    },
    {
      title: (
        <Tooltip title="An empty value in a required field stops the export and names the field. Mark the regulator's mandatory elements, and nothing else.">
          <span>Required</span>
        </Tooltip>
      ),
      dataIndex: "required",
      width: 100,
      align: "center",
      render: (value: boolean, _row, index) => (
        <Switch
          size="small"
          checked={value}
          disabled={disabled}
          onChange={(checked) => {
            replace(index, { required: checked });
          }}
        />
      ),
    },
    {
      title: "",
      key: "actions",
      width: 110,
      render: (_value, _row, index) => (
        <Space size={0}>
          <Button
            size="small"
            type="text"
            aria-label="Move up"
            icon={<UpOutlined />}
            disabled={disabled || index === 0}
            onClick={() => {
              move(index, -1);
            }}
          />
          <Button
            size="small"
            type="text"
            aria-label="Move down"
            icon={<DownOutlined />}
            disabled={disabled || index === fields.length - 1}
            onClick={() => {
              move(index, 1);
            }}
          />
          <Button
            size="small"
            type="text"
            danger
            aria-label="Remove field"
            icon={<DeleteOutlined />}
            disabled={disabled}
            onClick={() => {
              onChange(fields.filter((_field, position) => position !== index));
            }}
          />
        </Space>
      ),
    },
  ];

  return (
    <Space direction="vertical" size="small" className="w-full">
      <Table<TemplateField>
        // The index: a field has no identity of its own until it is saved,
        // and two blank rows would otherwise collide on an empty key.
        rowKey={(_row, index) => String(index)}
        size="small"
        columns={columns}
        dataSource={[...fields]}
        pagination={false}
        locale={{ emptyText: "No fields in this section." }}
      />
      <Button
        size="small"
        icon={<PlusOutlined />}
        disabled={disabled}
        onClick={() => {
          onChange([...fields, BLANK_FIELD]);
        }}
      >
        Add a field
      </Button>
    </Space>
  );
}
