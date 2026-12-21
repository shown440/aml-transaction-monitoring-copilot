/**
 * Filter bar for the user directory.
 *
 * Controlled by the page, which owns the filter state because the query
 * key is built from it. Keeping the state here instead would mean two
 * sources of truth for what the table is currently showing.
 *
 * The search box submits on Enter or on the button rather than on every
 * keystroke. A per-keystroke search would be a request per character
 * against an endpoint that hits the database with an `ILIKE`; the value
 * of live results does not pay for that on a roster of this size.
 */

import { ReloadOutlined, SearchOutlined } from "@ant-design/icons";
import { Button, Input, Select, Space, Tooltip } from "antd";
import { useEffect, useState, type ReactNode } from "react";

import type { UserFilters as UserFilterValues } from "@/features/users/api/users.queries";
import type { UserRole } from "@/shared/types/domain";
import { USER_ROLES } from "@/shared/types/domain";
import { humanise } from "@/shared/utils/format";

interface UserFiltersProps {
  readonly filters: UserFilterValues;
  readonly onChange: (next: UserFilterValues) => void;
  readonly onRefresh: () => void;
  readonly isFetching: boolean;
}

/** `undefined` means "any", which is the absence of the query parameter. */
const STATUS_OPTIONS = [
  { value: "active", label: "Active only" },
  { value: "inactive", label: "Deactivated only" },
] as const;

export function UserFilters({
  filters,
  onChange,
  onRefresh,
  isFetching,
}: UserFiltersProps): ReactNode {
  // A local mirror of the search text, so typing is responsive while the
  // committed value — the one in the query key — only moves on submit.
  const [searchDraft, setSearchDraft] = useState(filters.search ?? "");

  // Keeps the box in step when the page clears the filters from outside.
  useEffect(() => {
    setSearchDraft(filters.search ?? "");
  }, [filters.search]);

  const handleSearch = (value: string): void => {
    const trimmed = value.trim();
    // Back to page 1: page 3 of the previous result set is rarely page 3
    // of the new one, and showing an empty table would look like a bug.
    onChange({ ...filters, search: trimmed === "" ? undefined : trimmed, page: 1 });
  };

  return (
    <Space wrap size="small" className="mb-4">
      <Input.Search
        allowClear
        value={searchDraft}
        placeholder="Name or email"
        aria-label="Search users by name or email"
        enterButton={<SearchOutlined />}
        style={{ width: 260 }}
        onChange={(event) => {
          setSearchDraft(event.target.value);
        }}
        onSearch={handleSearch}
      />

      <Select<UserRole | undefined>
        allowClear
        placeholder="Any role"
        aria-label="Filter by role"
        style={{ width: 180 }}
        value={filters.role}
        options={USER_ROLES.map((role) => ({ value: role, label: humanise(role) }))}
        onChange={(role) => {
          onChange({ ...filters, role, page: 1 });
        }}
      />

      <Select<"active" | "inactive" | undefined>
        allowClear
        placeholder="Any status"
        aria-label="Filter by account status"
        style={{ width: 170 }}
        value={
          filters.isActive === undefined ? undefined : filters.isActive ? "active" : "inactive"
        }
        options={[...STATUS_OPTIONS]}
        onChange={(status) => {
          onChange({
            ...filters,
            isActive: status === undefined ? undefined : status === "active",
            page: 1,
          });
        }}
      />

      <Tooltip title="Reload the directory">
        <Button
          aria-label="Reload the user directory"
          icon={<ReloadOutlined />}
          loading={isFetching}
          onClick={onRefresh}
        />
      </Tooltip>
    </Space>
  );
}
