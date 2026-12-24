/**
 * Screen a name against the lists that are live right now.
 *
 * The question an analyst asks while clearing a case — "is this the same
 * person the list means?" — and the one an officer asks before
 * activating a list: "what would this actually match?".
 *
 * It reads the same index the engine reads and applies the rule's own
 * configured threshold, so the answer here cannot disagree with the
 * answer the engine would give. A test screen with a threshold of its own
 * would be worse than none: it would tell somebody a name was clear while
 * the engine was alerting on it.
 *
 * Each result offers the exemption request, because this is where
 * somebody concludes a match is not their customer. The request is
 * inactive until a second person approves it, and until then the match
 * keeps alerting.
 */

import { Alert, Button, Card, Empty, Form, Input, Space, Table, Tag, Tooltip } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useState } from "react";
import type { ReactNode } from "react";

import { useScreenName } from "@/features/watchlists/api/watchlists.queries";
import { NAME_TEST_MIN_LENGTH } from "@/features/watchlists/constants/api-endpoints";
import { ExemptionRequestModal } from "@/features/watchlists/components/ExemptionRequestModal";
import type { MatchBasis, WatchlistMatch } from "@/shared/types/domain";
import { countryFlag, humanise } from "@/shared/utils/format";
import { validatedValues } from "@/shared/utils/forms";

/** How much weight an analyst should put on each basis, worst last. */
const BASIS_HELP: Record<MatchBasis, string> = {
  exact: "The same name once punctuation, case and accents are normalised.",
  token_set:
    "The same names in a different order — a feed that sends the surname first is not a weaker match.",
  fuzzy: "Spelling variants, token by token. This is what catches transliterated names.",
  phonetic:
    "The names sound alike but the spellings are too far apart to stand on. The weakest basis: read it with the shared tokens in hand.",
};

const BASIS_COLOURS: Record<MatchBasis, string> = {
  exact: "red",
  token_set: "volcano",
  fuzzy: "orange",
  phonetic: "gold",
};

interface NameTestForm {
  readonly name: string;
}

export function NameTestTab(): ReactNode {
  const [form] = Form.useForm<NameTestForm>();
  const screen = useScreenName();
  const [exempting, setExempting] = useState<WatchlistMatch | null>(null);

  const columns: ColumnsType<WatchlistMatch> = [
    {
      title: "Listed name",
      dataIndex: "listed_name",
      render: (name: string, row) => (
        <Space size={2} direction="vertical">
          <span className="font-medium">{name}</span>
          <span className="text-muted text-xs font-mono">
            {row.watchlist} v{row.list_version} · {row.listed_id}
          </span>
        </Space>
      ),
    },
    {
      title: "Score",
      dataIndex: "score",
      width: 100,
      align: "right",
      // A decimal string straight from the server. Parsing it to a number
      // to format it would reintroduce the float this whole chain avoids.
      render: (score: string) => <span className="numeric-cell">{score}</span>,
    },
    {
      title: "Basis",
      dataIndex: "basis",
      width: 130,
      render: (basis: MatchBasis) => (
        <Tooltip title={BASIS_HELP[basis]}>
          <Tag color={BASIS_COLOURS[basis]}>{humanise(basis)}</Tag>
        </Tooltip>
      ),
    },
    {
      title: "Shared names",
      dataIndex: "shared_tokens",
      width: 220,
      render: (tokens: readonly string[]) =>
        tokens.length === 0 ? (
          <Tooltip title="No name part in common — a phonetic coincidence, however high the score.">
            <span className="text-muted">none</span>
          </Tooltip>
        ) : (
          <span className="text-xs">{tokens.join(", ")}</span>
        ),
    },
    {
      title: "Entity",
      dataIndex: "entity_type",
      width: 140,
      render: (value: WatchlistMatch["entity_type"], row) => (
        <Space size={4} direction="vertical">
          <Tag style={{ margin: 0 }}>{humanise(value)}</Tag>
          {row.listed_country === "" ? null : (
            <span className="text-muted text-xs">
              {countryFlag(row.listed_country)} {row.listed_country}
            </span>
          )}
        </Space>
      ),
    },
    {
      title: "",
      key: "actions",
      width: 150,
      render: (_value, row) => (
        <Button
          size="small"
          onClick={() => {
            setExempting(row);
          }}
        >
          Not my customer
        </Button>
      ),
    },
  ];

  const submit = async (): Promise<void> => {
    const values = await validatedValues(form);
    if (values === null) return;
    await screen.mutateAsync({ name: values.name.trim() }).catch(() => undefined);
  };

  return (
    <div className="flex flex-col gap-4">
      <Alert
        type="info"
        showIcon
        message="This is the engine's answer, not a second opinion"
        description="The same index, the same threshold and the same scoring the rule uses. Nothing is recorded by running it: the name is sent in the request body rather than a query string, so it stays out of access logs and proxy caches."
      />

      <Card size="small">
        <Form form={form} layout="inline" onFinish={() => void submit()}>
          <Form.Item
            name="name"
            label="Name"
            rules={[
              { required: true, message: "Enter a name to screen." },
              {
                min: NAME_TEST_MIN_LENGTH,
                message: `At least ${String(NAME_TEST_MIN_LENGTH)} characters — a shorter name matches everything.`,
              },
            ]}
            style={{ minWidth: 360 }}
          >
            <Input placeholder="Mohammad Khaled Hossain" allowClear />
          </Form.Item>
          <Form.Item>
            <Button type="primary" htmlType="submit" loading={screen.isPending}>
              Screen this name
            </Button>
          </Form.Item>
        </Form>
      </Card>

      {screen.isError ? (
        <Alert
          type="error"
          showIcon
          message="That name could not be screened"
          description={screen.error.message}
        />
      ) : null}

      {screen.isSuccess ? (
        screen.data.match_count === 0 ? (
          <Empty
            description={`No active list entry scores at or above the configured threshold for "${screen.data.name}".`}
          />
        ) : (
          <Table<WatchlistMatch>
            rowKey={(row) => `${row.watchlist}-${row.listed_id}`}
            size="small"
            columns={columns}
            dataSource={[...screen.data.matches]}
            pagination={false}
          />
        )
      ) : null}

      <ExemptionRequestModal
        match={exempting}
        onClose={() => {
          setExempting(null);
        }}
      />
    </div>
  );
}
