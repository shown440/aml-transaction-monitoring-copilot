/**
 * Tests for the filings screen.
 *
 * MSW rather than a mocked API client, so the request the UI builds is
 * the thing under test — a wrong field name is exactly what a mock hides,
 * because it accepts whatever it is handed.
 *
 * Three claims are load-bearing here, and each one is a missed reporting
 * deadline if the screen gets it wrong:
 *
 *   1. **Approved is not sent.** A filing sitting in `approved` is the
 *      shape a missed deadline actually has, so the status reads
 *      "approved, not sent" rather than the flattering "approved".
 *   2. **Nothing is transmitted from here.** The system produces a
 *      document; a human sends it on the regulator's own channel and
 *      types the acknowledgement back in.
 *   3. **A produced document is immutable.** Producing a second time
 *      returns the first document's bytes, and says so — the regulator
 *      holds that copy, and a silent re-render would make the file on
 *      record differ from the file in their hands.
 *
 * Role gating is asserted as a courtesy, not a boundary: every route
 * re-reads the caller's role server-side. See RoleGuard's header.
 */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { App as AntApp } from "antd";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { MemoryRouter } from "react-router-dom";
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import { FilingsPage } from "@/features/filings/FilingsPage";
import type {
  Filing,
  FilingExportRecord,
  FilingFieldCatalogue,
  FilingTemplate,
  FilingTemplateVersion,
  User,
  UserRole,
} from "@/shared/types/domain";

const API = "http://localhost:8000/api/v1";

const useAuthMock = vi.hoisted(() => vi.fn());

vi.mock("@/features/auth/AuthProvider", () => ({
  useAuth: useAuthMock,
}));

function setupUser(): ReturnType<typeof userEvent.setup> {
  // antd's modal mask carries pointer-events rules jsdom reports in a way
  // user-event reads as "unclickable"; a real browser lays the mask out
  // behind the dialog. Same note as RulesPage.test.tsx.
  return userEvent.setup({ pointerEventsCheck: 0 });
}

function buildUser(role: UserRole, userId = "USRADMIN"): User {
  return {
    user_id: userId,
    email: `${role}@example.com`,
    full_name: `A ${role}`,
    role,
    is_active: true,
    created_at: "2026-01-01T00:00:00Z",
    last_login_at: "2026-02-01T09:00:00Z",
    must_change_password: false,
    is_locked: false,
  };
}

function buildFiling(overrides: Partial<Filing> = {}): Filing {
  return {
    id: "FIL1",
    filing_ref: "STR-2026-000001",
    alert_id: "ALT1D5A94FDB715",
    filing_type: "str",
    status: "pending_approval",
    narrative_text: "The account received four cash deposits just below the reporting threshold.",
    evidence_hash: "2b7c1d4e5a6b7c8d9e0f1a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d5e6f",
    narrative_id: "NAR1",
    drafted_by: "USRANALYST",
    drafted_at: "2026-12-18T09:00:00Z",
    approved_by: null,
    approved_at: null,
    submitted_at: null,
    regulator_ack_ref: null,
    rejection_reason: null,
    is_submittable: false,
    // The regulator's side, which is null until something is transmitted.
    ack_state: null,
    ack_state_label: null,
    ack_due_at: null,
    acknowledged_at: null,
    is_outstanding: false,
    created_at: "2026-12-18T09:00:00Z",
    updated_at: "2026-12-18T09:00:00Z",
    ...overrides,
  };
}

function buildExport(overrides: Partial<FilingExportRecord> = {}): FilingExportRecord {
  return {
    id: "EXP1",
    filing_id: "FIL1",
    template_version_id: "FTV1",
    export_format: "xml",
    byte_size: 4096,
    content_sha256: "aa11bb22cc33dd44ee55ff6677889900aabbccddeeff00112233445566778899",
    substitutions: [],
    rendered_by: "USRANALYST",
    rendered_at: "2026-12-18T10:00:00Z",
    ...overrides,
  };
}

function buildTemplate(overrides: Partial<FilingTemplate> = {}): FilingTemplate {
  return {
    id: "FT1",
    code: "STR-XML",
    name: "STR — goAML-style XML",
    description: "The suspicious transaction report as XML.",
    filing_type: "str",
    export_format: "xml",
    is_enabled: true,
    current_version: 1,
    created_at: "2026-11-01T00:00:00Z",
    updated_at: "2026-12-01T00:00:00Z",
    ...overrides,
  };
}

function buildTemplateVersion(
  overrides: Partial<FilingTemplateVersion> = {},
): FilingTemplateVersion {
  return {
    id: "FTV1",
    template_id: "FT1",
    version: 1,
    status: "active",
    body: {
      header: [
        {
          key: "report_reference",
          label: "Report reference",
          source: "filing_ref",
          literal: "",
          transform: "none",
          required: true,
        },
      ],
      rows: [
        {
          key: "amount",
          label: "Amount",
          source: "txn_amount",
          literal: "",
          transform: "money_grouped",
          required: true,
        },
      ],
      options: {
        xml_root: "report",
        xml_header_element: "header",
        xml_record_element: "transaction",
        xml_namespace: "",
        csv_delimiter: ",",
        csv_include_header: true,
        pdf_page_size: "a4",
        pdf_title: "Suspicious Transaction Report",
        pdf_footer: "",
      },
    },
    checksum: "ff00112233445566778899aabbccddeeff00112233445566778899aabbccddee",
    notes: "Initial mapping",
    authored_by: "USRADMIN",
    activated_by: "USROFFICER",
    decided_at: "2026-11-02T00:00:00Z",
    decision_reason: "",
    valid_from: "2026-11-02T00:00:00Z",
    valid_to: null,
    created_at: "2026-11-01T00:00:00Z",
    ...overrides,
  };
}

const FIELD_CATALOGUE: FilingFieldCatalogue = {
  literal_source: "literal",
  report_fields: [
    {
      key: "filing_ref",
      label: "Filing reference",
      scope: "report",
      value_type: "text",
      help_text: "The reference this institution gave the report.",
    },
  ],
  transaction_fields: [
    {
      key: "txn_amount",
      label: "Transaction amount",
      scope: "transaction",
      value_type: "money",
      help_text: "The amount, as an exact decimal string.",
    },
  ],
};

/** Captured so a test can assert on what the UI actually sent. */
let lastDraftBody: Record<string, unknown> | null = null;
let lastDecisionBody: Record<string, unknown> | null = null;
let lastFilingsQuery: URLSearchParams | null = null;
let exportCalls = 0;
let downloadCalls = 0;

/** Stand-in document bytes for the download path. */
const DOCUMENT_BYTES = '<?xml version="1.0" encoding="UTF-8"?>\n<report />\n';

function filingsHandler(filings: readonly Filing[]): ReturnType<typeof http.get> {
  return http.get(`${API}/filings`, ({ request }) => {
    const url = new URL(request.url);
    // The badge counts with `limit=1` on the same path, so the filter
    // assertions read the table's request rather than the badge's.
    if (url.searchParams.get("limit") !== "1") {
      lastFilingsQuery = url.searchParams;
    }
    return HttpResponse.json({
      total: filings.length,
      limit: 25,
      offset: 0,
      filings,
    });
  });
}

const server = setupServer(
  filingsHandler([buildFiling()]),
  http.get(`${API}/filings/outstanding`, () =>
    HttpResponse.json({ total: 0, overdue: 0, filings: [] }),
  ),
  http.get(`${API}/filings/fields`, () => HttpResponse.json(FIELD_CATALOGUE)),
  http.get(`${API}/filings/templates`, () =>
    HttpResponse.json({ count: 1, templates: [buildTemplate()] }),
  ),
  http.get(`${API}/filings/templates/:code/versions`, ({ params }) =>
    HttpResponse.json({
      code: String(params.code),
      count: 1,
      versions: [buildTemplateVersion()],
    }),
  ),
  http.get(`${API}/filings/:filingId`, () =>
    HttpResponse.json({ filing: buildFiling(), exports: [buildExport()] }),
  ),
  http.post(`${API}/filings`, async ({ request }) => {
    lastDraftBody = (await request.json()) as Record<string, unknown>;
    return HttpResponse.json({
      filing: buildFiling({ id: "FIL2", filing_ref: "STR-2026-000002", status: "draft" }),
      narrative_from_model: true,
    });
  }),
  http.post(`${API}/filings/:filingId/approve`, async ({ request }) => {
    lastDecisionBody = (await request.json()) as Record<string, unknown>;
    return HttpResponse.json({ filing: buildFiling({ status: "approved" }) });
  }),
  http.post(`${API}/filings/:filingId/reject`, async ({ request }) => {
    lastDecisionBody = (await request.json()) as Record<string, unknown>;
    return HttpResponse.json({ filing: buildFiling({ status: "rejected" }) });
  }),
  http.post(`${API}/filings/:filingId/export/:format`, () => {
    exportCalls += 1;
    return HttpResponse.json({ export: buildExport() });
  }),
  http.get(`${API}/filings/:filingId/export/:format`, () => {
    // No X-Content-SHA256: what a deployment that forgot to expose the
    // header to this origin looks like from the browser's side.
    downloadCalls += 1;
    return new HttpResponse(DOCUMENT_BYTES, {
      headers: {
        "Content-Type": "application/xml",
        "Content-Disposition": 'attachment; filename="CTR-2026-000001.xml"',
      },
    });
  }),
);

beforeAll(() => {
  server.listen({ onUnhandledRequest: "error" });
});
afterEach(() => {
  server.resetHandlers();
  lastDraftBody = null;
  lastDecisionBody = null;
  lastFilingsQuery = null;
  exportCalls = 0;
  downloadCalls = 0;
});
afterAll(() => {
  server.close();
});

function renderPage(role: UserRole = "admin", userId = "USRADMIN"): void {
  useAuthMock.mockReturnValue({ user: buildUser(role, userId) });

  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });

  render(
    <QueryClientProvider client={queryClient}>
      <AntApp>
        <MemoryRouter>
          <FilingsPage />
        </MemoryRouter>
      </AntApp>
    </QueryClientProvider>,
  );
}

async function openTab(name: RegExp): Promise<void> {
  const user = setupUser();
  await user.click(await screen.findByRole("tab", { name }));
}

describe("what the queue says about a filing's state", () => {
  it("states that nothing is transmitted from this screen", async () => {
    renderPage("analyst", "USRANALYST");
    expect(
      await screen.findByText(/does not transmit anything to a regulator/i),
    ).toBeInTheDocument();
  });

  // The whole point of the status column: an approved filing nobody sent
  // is the state a missed deadline is actually in.
  it("reads an approved filing as approved, not sent", async () => {
    server.use(
      filingsHandler([
        buildFiling({
          status: "approved",
          approved_by: "USROFFICER",
          approved_at: "2026-12-18T11:00:00Z",
          is_submittable: true,
        }),
      ]),
    );
    renderPage("analyst", "USRANALYST");

    expect(await screen.findByText("approved, not sent")).toBeInTheDocument();
  });

  it("shows a transmitted filing's status and the regulator's silence side by side", async () => {
    server.use(
      filingsHandler([
        buildFiling({
          status: "submitted",
          submitted_at: "2026-12-18T12:00:00Z",
          regulator_ack_ref: null,
          ack_state: "awaiting",
          ack_state_label: "Awaiting acknowledgement",
          ack_due_at: "2026-12-23T12:00:00Z",
          is_outstanding: true,
        }),
      ]),
    );
    renderPage("analyst", "USRANALYST");

    // Two separate facts in two separate columns: what we did, and what
    // they have said. Collapsing them is the thing this feature exists
    // to stop.
    expect(await screen.findByText("submitted")).toBeInTheDocument();
    expect(screen.getByText("Awaiting acknowledgement")).toBeInTheDocument();
  });

  it("asks the server for the approval queue rather than filtering locally", async () => {
    const user = setupUser();
    renderPage("compliance_officer", "USROFFICER");

    await screen.findByText("STR-2026-000001");
    await user.click(screen.getByRole("switch"));

    // A maker-checker queue filtered in the browser would still contain the
    // viewer's own drafts, which they can never sign.
    await waitFor(() => {
      expect(lastFilingsQuery?.get("awaiting_my_approval")).toBe("true");
    });
  }, 20_000);
});

describe("who may review", () => {
  it("offers a compliance officer the review action on a pending filing", async () => {
    renderPage("compliance_officer", "USROFFICER");
    expect(await screen.findByRole("button", { name: /review/i })).toBeInTheDocument();
  });

  it("does not offer it to an analyst, who still sees the filing", async () => {
    renderPage("analyst", "USRANALYST");
    expect(await screen.findByText("STR-2026-000001")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /review/i })).not.toBeInTheDocument();
    expect(screen.getByText("awaiting approval")).toBeInTheDocument();
  });
});

describe("drafting a filing", () => {
  it("refuses a draft with no alert, and says which narrative was filed", async () => {
    const user = setupUser();
    renderPage("analyst", "USRANALYST");

    await user.click(await screen.findByRole("button", { name: /draft a filing/i }));
    const dialog = await screen.findByRole("dialog");

    // An empty alert must not reach the server: a filing is always about
    // one alert, and the server would refuse it anyway.
    await user.click(within(dialog).getByRole("button", { name: /^draft$/i }));
    expect(
      await within(dialog).findByText(/a filing is always about one alert/i),
    ).toBeInTheDocument();
    expect(lastDraftBody).toBeNull();

    await user.click(within(dialog).getByLabelText(/alert/i));
    await user.paste("ALT1D5A94FDB715");
    await user.click(within(dialog).getByRole("button", { name: /^draft$/i }));

    await waitFor(() => {
      expect(lastDraftBody).not.toBeNull();
    });
    expect(lastDraftBody?.alert_id).toBe("ALT1D5A94FDB715");
    // The default is the suspicious report, not the threshold one: a CTR is
    // only available where the threshold actually fired.
    expect(lastDraftBody?.filing_type).toBe("str");
    expect(lastDraftBody?.narrative_text).toBe("");

    expect(await screen.findByText(/drafted from the model's narrative/i)).toBeInTheDocument();
  }, 30_000);
});

describe("producing the document", () => {
  it("says a second production returned the first document unchanged", async () => {
    const user = setupUser();
    renderPage("analyst", "USRANALYST");

    await user.click(await screen.findByRole("button", { name: /^open$/i }));
    const drawer = await screen.findByRole("dialog");

    // The XML already exists on this filing, so the button reads "XML
    // produced" and pressing it must report that the stored bytes came
    // back rather than claiming a fresh render.
    await user.click(within(drawer).getByRole("button", { name: /xml produced/i }));

    await waitFor(() => {
      expect(exportCalls).toBe(1);
    });
    expect(await screen.findByText(/returned unchanged/i)).toBeInTheDocument();
  }, 30_000);
});

describe("downloading a produced document", () => {
  it("says the bytes were not checked when the response carries no checksum", async () => {
    const user = setupUser();
    // jsdom implements no object URLs. Only these two methods are
    // replaced — swapping the whole `URL` global would take its
    // constructor with it, which every later request needs.
    const createObjectURL = vi.fn(() => "blob:stub");
    const original = Object.getOwnPropertyDescriptor(URL, "createObjectURL");
    Object.defineProperty(URL, "createObjectURL", { value: createObjectURL, configurable: true });
    Object.defineProperty(URL, "revokeObjectURL", { value: vi.fn(), configurable: true });
    // Saving is an anchor click, and jsdom answers a click on an anchor by
    // trying to navigate to its href. It cannot navigate, so it prints a
    // "Not implemented" stack that reads like a failure in a passing test.
    // Recording the click instead both silences that and asserts the thing
    // the test is actually about: that the save was triggered.
    const anchorClick = vi
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(() => undefined);

    try {
      renderPage("analyst", "USRANALYST");
      await user.click(await screen.findByRole("button", { name: /^open$/i }));
      const drawer = await screen.findByRole("dialog");
      // One Download button per format; only the produced one is enabled.
      const downloads = within(drawer).getAllByRole("button", { name: /^download$/i });
      const enabled = downloads.find((button) => !button.hasAttribute("disabled"));
      expect(enabled).toBeDefined();
      await user.click(enabled!);

      await waitFor(() => {
        expect(downloadCalls).toBe(1);
      });
      // Saved, but the screen must not claim the checksum matched: nothing
      // was compared, which is the one thing a silent pass would hide.
      expect(await screen.findByText(/carried no checksum/i)).toBeInTheDocument();
      expect(createObjectURL).toHaveBeenCalledTimes(1);
      expect(anchorClick).toHaveBeenCalledTimes(1);
    } finally {
      anchorClick.mockRestore();
      if (original !== undefined) Object.defineProperty(URL, "createObjectURL", original);
    }
  }, 30_000);
});

describe("deciding a filing", () => {
  it("requires a reason to send one back, and sends it", async () => {
    const user = setupUser();
    renderPage("compliance_officer", "USROFFICER");

    await user.click(await screen.findByRole("button", { name: /review/i }));
    const drawer = await screen.findByRole("dialog");
    await user.click(within(drawer).getByRole("button", { name: /send back/i }));

    // The drawer is itself a dialog, so the decision modal is found by its
    // own title rather than by role alone.
    const dialog = await screen.findByRole("dialog", {
      name: /send STR-2026-000001 back\?/i,
    });
    await user.click(within(dialog).getByRole("textbox"));
    await user.paste("The narrative cites a figure that is not in the evidence");
    await user.click(within(dialog).getByRole("button", { name: /send back/i }));

    await waitFor(() => {
      expect(lastDecisionBody).not.toBeNull();
    });
    expect(lastDecisionBody?.reason).toBe(
      "The narrative cites a figure that is not in the evidence",
    );
  }, 30_000);
});

describe("the export templates", () => {
  it("reads a template with no version in force as not producing", async () => {
    server.use(
      http.get(`${API}/filings/templates`, () =>
        HttpResponse.json({
          count: 1,
          templates: [buildTemplate({ current_version: 0 })],
        }),
      ),
    );
    renderPage("admin");
    await openTab(/export templates/i);

    expect(await screen.findByText("not producing")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^v1$/ })).not.toBeInTheDocument();
  });

  it("shows an analyst the mapping state without a way to change it", async () => {
    renderPage("analyst", "USRANALYST");
    await openTab(/export templates/i);

    expect(await screen.findByText("STR-XML")).toBeInTheDocument();
    expect(screen.queryByRole("switch")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /edit mapping/i })).not.toBeInTheDocument();
  });
});
