/**
 * Tests for the export templates screen, and in particular for
 * registering one.
 *
 * Registration was reachable through the API and through nothing else:
 * every other template action — new version, activate, reject, preview,
 * in or out of use — had a control, and adding a template did not. An
 * endpoint with no screen is a feature only its author can use, so these
 * tests pin both halves: that an administrator can register one, and that
 * nobody below an administrator is offered the control at all.
 *
 * What is asserted is the request the screen builds, not the markup around
 * it. The code is uppercased on the way out and a duplicate is refused in
 * the browser, so both are checked against what the server would receive.
 */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App as AntApp } from "antd";
import { http, HttpResponse } from "msw";
import { setupServer } from "msw/node";
import { MemoryRouter } from "react-router-dom";
import { afterAll, afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import { TemplatesTab } from "@/features/filings/components/TemplatesTab";
import type { FilingTemplate, User, UserRole } from "@/shared/types/domain";

const API = "http://localhost:8000/api/v1";

const useAuthMock = vi.hoisted(() => vi.fn());

vi.mock("@/features/auth/AuthProvider", () => ({
  useAuth: useAuthMock,
}));

const RANK: Readonly<Record<UserRole, number>> = {
  analyst: 0,
  supervisor: 1,
  compliance_officer: 2,
  admin: 3,
};

function buildAuthUser(role: UserRole): User {
  return {
    user_id: "USRTPL",
    email: `${role}@example.com`,
    full_name: `A ${role}`,
    role,
    is_active: true,
    created_at: "2026-01-01T00:00:00Z",
    last_login_at: "2026-12-01T09:00:00Z",
    must_change_password: false,
    is_locked: false,
  };
}

function buildTemplate(overrides: Partial<FilingTemplate> = {}): FilingTemplate {
  return {
    id: "TPL1",
    code: "STR_XML",
    name: "STR submission, XML",
    description: "",
    filing_type: "str",
    export_format: "xml",
    is_enabled: true,
    current_version: 3,
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-11-01T09:00:00Z",
    ...overrides,
  };
}

/** Every request body the screen posted, so a test can assert on it. */
let posted: Record<string, unknown>[] = [];
let templates: FilingTemplate[] = [];
let createStatus = 201;

const server = setupServer(
  http.get(`${API}/filings/templates`, () =>
    HttpResponse.json({ count: templates.length, templates }),
  ),
  http.get(`${API}/filings/fields`, () => HttpResponse.json({ groups: [], fields: [] })),
  http.post(`${API}/filings/templates`, async ({ request }) => {
    const body = (await request.json()) as Record<string, unknown> & { code: string };
    posted.push(body);
    if (createStatus !== 201) {
      return HttpResponse.json(
        { detail: "A template with that code already exists." },
        { status: createStatus },
      );
    }
    return HttpResponse.json(
      { template: buildTemplate({ id: "TPL9", code: body.code, current_version: 0 }) },
      { status: 201 },
    );
  }),
);

beforeAll(() => {
  server.listen({ onUnhandledRequest: "error" });
});
afterEach(() => {
  server.resetHandlers();
  posted = [];
  templates = [];
  createStatus = 201;
  vi.clearAllMocks();
});
afterAll(() => {
  server.close();
});

function renderTab(role: UserRole): ReturnType<typeof render> {
  useAuthMock.mockReturnValue({
    user: buildAuthUser(role),
    isLoading: false,
    login: vi.fn(),
    logout: vi.fn(),
    can: (minimum: UserRole) => RANK[role] >= RANK[minimum],
  });
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <AntApp>
        <MemoryRouter>
          <TemplatesTab />
        </MemoryRouter>
      </AntApp>
    </QueryClientProvider>,
  );
}

/** Pick an option out of an antd Select by its visible text. */
async function choose(
  user: ReturnType<typeof userEvent.setup>,
  label: string,
  optionText: string | RegExp,
): Promise<void> {
  await user.click(screen.getByLabelText(label));
  const option = await screen.findByTitle(optionText);
  await user.click(option);
}

describe("the templates screen", () => {
  it("lists what the server returned", async () => {
    templates = [buildTemplate()];
    renderTab("analyst");

    expect(await screen.findByText("STR_XML")).toBeInTheDocument();
    expect(screen.getByText("STR submission, XML")).toBeInTheDocument();
  });

  it("warns that a template with no version in force produces nothing", async () => {
    templates = [buildTemplate({ current_version: 0 })];
    renderTab("analyst");

    expect(await screen.findByText("not producing")).toBeInTheDocument();
    expect(screen.getByText(/cannot produce a document/)).toBeInTheDocument();
  });
});

describe("registering a template", () => {
  it("is not offered below an administrator", async () => {
    templates = [buildTemplate()];
    renderTab("compliance_officer");

    await screen.findByText("STR_XML");
    expect(screen.queryByRole("button", { name: "Register template" })).not.toBeInTheDocument();
    // Not offered is not the same as refused. The guard first shipped
    // without a `fallback`, which put a full-page "Not permitted" panel
    // above a table every role is allowed to read — found by
    // screenshotting the tab as each role.
    expect(screen.queryByText("Not permitted")).not.toBeInTheDocument();
    // The table itself stays readable for them.
    expect(screen.getByText("STR_XML")).toBeInTheDocument();
  });

  it("posts the code uppercased, with the report and format chosen", async () => {
    templates = [buildTemplate()];
    const user = userEvent.setup();
    renderTab("admin");

    await user.click(await screen.findByRole("button", { name: "Register template" }));
    await user.type(await screen.findByLabelText("Code"), "ctr_csv_v2");
    await user.type(screen.getByLabelText("Name"), "CTR submission, CSV");
    await choose(user, "Report", /CTR/);
    await choose(user, "Format", "CSV");
    await user.click(screen.getByRole("button", { name: "Register" }));

    await waitFor(() => {
      expect(posted).toHaveLength(1);
    });
    expect(posted[0]).toEqual({
      code: "CTR_CSV_V2",
      name: "CTR submission, CSV",
      filing_type: "ctr",
      export_format: "csv",
      description: "",
    });
  });

  it("refuses a code already in the table without asking the server", async () => {
    templates = [buildTemplate({ code: "STR_XML" })];
    const user = userEvent.setup();
    renderTab("admin");

    await user.click(await screen.findByRole("button", { name: "Register template" }));
    await user.type(await screen.findByLabelText("Code"), "str_xml");
    await user.type(screen.getByLabelText("Name"), "Duplicate");
    await choose(user, "Report", /STR/);
    await choose(user, "Format", "XML");
    await user.click(screen.getByRole("button", { name: "Register" }));

    expect(await screen.findByText("That code is already registered.")).toBeInTheDocument();
    expect(posted).toHaveLength(0);
  });

  it("refuses a code with characters a code may not carry", async () => {
    templates = [];
    const user = userEvent.setup();
    renderTab("admin");

    await user.click(await screen.findByRole("button", { name: "Register template" }));
    await user.type(await screen.findByLabelText("Code"), "str xml!");
    await user.click(screen.getByRole("button", { name: "Register" }));

    expect(await screen.findByText(/3-30 characters/)).toBeInTheDocument();
    expect(posted).toHaveLength(0);
  });

  it("keeps the form open when the server refuses the template", async () => {
    templates = [];
    createStatus = 409;
    const user = userEvent.setup();
    renderTab("admin");

    await user.click(await screen.findByRole("button", { name: "Register template" }));
    await user.type(await screen.findByLabelText("Code"), "STR_XML_V3");
    await user.type(screen.getByLabelText("Name"), "Third XML template");
    await choose(user, "Report", /STR/);
    await choose(user, "Format", "XML");
    await user.click(screen.getByRole("button", { name: "Register" }));

    await waitFor(() => {
      expect(posted).toHaveLength(1);
    });
    // The typed code survives the refusal: retyping it is the fastest way
    // to lose a character nobody notices.
    expect(screen.getByLabelText("Code")).toHaveValue("STR_XML_V3");
  });
});
