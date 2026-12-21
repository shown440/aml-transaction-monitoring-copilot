/**
 * The names inside one uploaded version.
 *
 * Paged and searched on the server. A sanctions list runs to tens of
 * thousands of entries, and fetching it to filter in the browser would
 * move the whole list over the wire to answer one question about one
 * name.
 *
 * Aliases are shown beside the primary name because they are not
 * decoration: each one is indexed as its own screening name, so a match
 * on an alias is a match on this entry.
 */

import { Drawer, Input, Space, Table, Tag } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useState } from "react";
import type { ReactNode } from "react";

import { useWatchlistEntries } from "@/features/watchlists/api/watchlists.queries";
import { ErrorState, TableSkeleton } from "@/shared/components/states";
import { features } from "@/shared/config/environment";
import type { WatchlistEntry, WatchlistVersion } from "@/shared/types/domain";
import { countryFlag, formatDate, humanise } from "@/shared/utils/format";

interface EntriesDrawerProps {
  readonly version: WatchlistVersion | null;
  readonly onClose: () => void;
}

export function EntriesDrawer({ version, onClose }: EntriesDrawerProps): ReactNode {
  const [page, setPage] = useState(1);
  const [search, setSearch] = useState("");
  const entries = useWatchlistEntries(version?.id, { page, search });

  const columns: ColumnsType<WatchlistEntry> = [
    {
      title: "Listed id",
      dataIndex: "external_id",
      width: 120,
      render: (value: string) => <span className="font-mono text-xs">{value}</span>,
    },
    {
      title: "Name",
      dataIndex: "full_name",
      render: (name: string, row) => (
        <Space size={2} direction="vertical">
          <span className="font-medium">{name}</span>
          {row.aliases.length > 0 ? (
            <span className="text-muted text-xs">also screened as: {row.aliases.join("; ")}</span>
          ) : null}
        </Space>
      ),
    },
    {
      title: "Type",
      dataIndex: "entity_type",
      width: 130,
      render: (value: WatchlistEntry["entity_type"]) => <Tag>{humanise(value)}</Tag>,
    },
    {
      title: "Country",
      dataIndex: "country",
      width: 110,
      render: (code: string | null) =>
        code === null ? <span className="text-muted">—</span> : `${countryFlag(code)} ${code}`,
    },
    {
      title: "Born",
      dataIndex: "date_of_birth",
      width: 120,
      render: (value: string | null) =>
        value === null ? <span className="text-muted">—</span> : formatDate(value),
    },
    {
      title: "Programmes",
      dataIndex: "programs",
      width: 200,
      render: (programs: readonly string[]) =>
        programs.length === 0 ? (
          <span className="text-muted">—</span>
        ) : (
          <Space size={2} wrap>
            {programs.map((programme) => (
              <Tag key={programme} style={{ margin: 0 }}>
                {programme}
              </Tag>
            ))}
          </Space>
        ),
    },
  ];

  return (
    <Drawer
      open={version !== null}
      width={900}
      title={version === null ? "Names" : `v${String(version.version)} — names on this version`}
      onClose={() => {
        setSearch("");
        setPage(1);
        onClose();
      }}
      destroyOnClose
    >
      <Input.Search
        allowClear
        placeholder="Search the names in this version"
        className="mb-3"
        onSearch={(value) => {
          setSearch(value.trim());
          setPage(1);
        }}
      />

      {entries.isPending ? <TableSkeleton rows={6} /> : null}
      {entries.isError ? (
        <ErrorState
          error={entries.error}
          onRetry={() => {
            void entries.refetch();
          }}
        />
      ) : null}
      {entries.isSuccess ? (
        <Table<WatchlistEntry>
          rowKey="id"
          size="small"
          columns={columns}
          dataSource={[...entries.data.entries]}
          pagination={{
            current: page,
            pageSize: features.tablePageSize,
            total: entries.data.total,
            showSizeChanger: false,
            onChange: setPage,
          }}
        />
      ) : null}
    </Drawer>
  );
}
