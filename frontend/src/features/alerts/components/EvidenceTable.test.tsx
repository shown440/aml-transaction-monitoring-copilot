/**
 * Tests for the generic evidence renderer.
 *
 * The renderer is deliberately generic — a new rule must not need a
 * frontend change — and that generality is exactly where it can fail
 * quietly. Evidence arrives typed `unknown`, and the network rules were
 * the first to put a list of objects in a payload: rendered with
 * `String(item)`, every leg of a laundering cycle read "[object Object]"
 * while the table itself looked perfectly healthy.
 *
 * So these assert the two things a generic renderer owes an analyst:
 * nothing is dropped, and nothing is shown as a stringified type name.
 */

import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { EvidenceTable } from "@/features/alerts/components/EvidenceTable";

const CYCLE_EVIDENCE = {
  hops: 3,
  path: ["ACC-000001", "ACC-RING-B", "ACC-RING-C", "ACC-000001"],
  legs: [
    {
      txn_id: "LEG0",
      from_account: "ACC-000001",
      to_account: "ACC-RING-B",
      amount: "900000.00",
      amount_minor: 90_000_000,
      occurred_at: "2026-06-01T09:00:00Z",
    },
    {
      txn_id: "LEG1",
      from_account: "ACC-RING-B",
      to_account: "ACC-RING-C",
      amount: "880000.00",
      amount_minor: 88_000_000,
      occurred_at: "2026-06-02T09:00:00Z",
    },
  ],
  amount_sent: "900000.00",
  amount_sent_minor: 90_000_000,
  amount_returned: "870000.00",
  search_truncated: false,
  basis: "a directed cycle in the counterparty graph, in time order",
} as const;

describe("EvidenceTable", () => {
  it("renders a cycle's route as a path, not as unrelated accounts", () => {
    render(<EvidenceTable evidence={CYCLE_EVIDENCE} />);

    // The sequence is the finding: the origin appears at both ends.
    const accounts = screen.getAllByText("ACC-000001");
    expect(accounts.length).toBeGreaterThanOrEqual(2);
    expect(screen.getAllByText("→").length).toBeGreaterThanOrEqual(3);
  });

  it("renders each leg with its two accounts and its amount", () => {
    render(<EvidenceTable evidence={CYCLE_EVIDENCE} />);

    const legs = screen.getByText(/^Legs$/i).closest("tr");
    expect(legs).not.toBeNull();
    const cell = within(legs as HTMLElement);
    expect(cell.getByText("ACC-RING-C")).toBeInTheDocument();
    // Formatted with the currency and this locale's grouping (৳ 8,80,000.00),
    // from the exact decimal string the engine hashed.
    expect(cell.getByText(/8,80,000\.00/)).toBeInTheDocument();
  });

  it("never renders an object as its type name", () => {
    const { container } = render(<EvidenceTable evidence={CYCLE_EVIDENCE} />);

    expect(container.textContent).not.toContain("[object Object]");
  });

  it("hides the minor-unit mirror of a money field", () => {
    const { container } = render(<EvidenceTable evidence={CYCLE_EVIDENCE} />);

    // 90,000,000 paisa is the same figure twice; the analyst reads one.
    expect(container.textContent).not.toContain("9,00,00,000");
    expect(screen.getByText(/Amount sent/i)).toBeInTheDocument();
  });

  it("renders a boolean as a tag rather than as text", () => {
    render(<EvidenceTable evidence={CYCLE_EVIDENCE} />);

    const row = screen.getByText(/Search truncated/i).closest("tr");
    expect(within(row as HTMLElement).getByText("no")).toBeInTheDocument();
  });

  it("shows unrecognised nested evidence rather than dropping it", () => {
    render(<EvidenceTable evidence={{ something_new: { nested: "value" } }} />);

    expect(screen.getByText(/"nested":"value"/)).toBeInTheDocument();
  });

  it("says so when there is nothing to show", () => {
    render(<EvidenceTable evidence={{}} />);

    expect(screen.getByText(/no structured evidence recorded/i)).toBeInTheDocument();
  });
});
