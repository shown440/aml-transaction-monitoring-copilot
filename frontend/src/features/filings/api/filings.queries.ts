/**
 * Filing and export-template hooks. Every call this feature makes is here.
 *
 * Three deliberate shapes:
 *
 * - **No delete.** A filing is never removed, in any state. A rejected
 *   filing is the record that something was drafted and refused, and an
 *   approved one may already be in a regulator's hands.
 * - **Producing a document is a mutation; reading one is not a query.**
 *   `useExportFiling` creates the artefact. `downloadExport` fetches the
 *   bytes imperatively rather than through `useQuery`, because caching a
 *   regulatory document in memory, keyed and retained, is not something a
 *   component should do by accident.
 * - **The preview is a mutation too.** It renders nothing durable, but it
 *   is triggered by a person pressing a button, its result is read once,
 *   and it must never be served from a cache after the template has been
 *   edited.
 */

import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseMutationResult,
  type UseQueryResult,
} from "@tanstack/react-query";

import {
  CONTENT_SHA256_HEADER,
  FILING_ENDPOINTS,
  PREVIEW_SAMPLE_HEADER,
  PREVIEW_SUBSTITUTIONS_HEADER,
} from "@/features/filings/constants/api-endpoints";
import { saveBlob, sha256Hex, type DownloadOutcome } from "@/shared/utils/download";
import { apiClient } from "@/shared/api/client";
import { features } from "@/shared/config/environment";
import type {
  AcknowledgementDraft,
  ExportFormat,
  Filing,
  FilingDetail,
  FilingDraftResult,
  FilingExportRecord,
  FilingFieldCatalogue,
  FilingPage,
  FilingStatus,
  FilingTemplate,
  FilingTemplatePage,
  FilingTemplateVersion,
  FilingTemplateVersionPage,
  FilingAcknowledgement,
  FilingType,
  OutstandingFilingPage,
  TemplateBody,
} from "@/shared/types/domain";

// ── Query keys ───────────────────────────────────────────────────────

export const filingKeys = {
  all: ["filings"] as const,
  lists: () => [...filingKeys.all, "list"] as const,
  list: (filters: string) => [...filingKeys.lists(), filters] as const,
  detail: (filingId: string) => [...filingKeys.all, "detail", filingId] as const,
  templates: () => [...filingKeys.all, "templates"] as const,
  templateList: (enabledOnly: boolean) => [...filingKeys.templates(), enabledOnly] as const,
  versions: (code: string) => [...filingKeys.all, "versions", code] as const,
  fields: () => [...filingKeys.all, "fields"] as const,
  outstanding: (overdueOnly: boolean) => [...filingKeys.all, "outstanding", overdueOnly] as const,
  acknowledgements: (filingId: string) =>
    [...filingKeys.all, "acknowledgements", filingId] as const,
} as const;

// ── Queries ──────────────────────────────────────────────────────────

export interface FilingFilters {
  readonly status?: FilingStatus | undefined;
  readonly filingType?: FilingType | undefined;
  readonly alertId?: string | undefined;
  /** Only filings this user may sign for — never their own drafts. */
  readonly awaitingMyApproval?: boolean | undefined;
  readonly page?: number | undefined;
  readonly pageSize?: number | undefined;
}

export function useFilings(filters: FilingFilters = {}): UseQueryResult<FilingPage> {
  const pageSize = filters.pageSize ?? features.tablePageSize;
  const page = filters.page ?? 1;
  const query = {
    status: filters.status,
    filing_type: filters.filingType,
    alert_id: filters.alertId === "" ? undefined : filters.alertId,
    awaiting_my_approval: filters.awaitingMyApproval === true ? true : undefined,
    limit: pageSize,
    offset: (page - 1) * pageSize,
  };

  return useQuery({
    queryKey: filingKeys.list(JSON.stringify(query)),
    queryFn: ({ signal }) => apiClient.get<FilingPage>(FILING_ENDPOINTS.filings, { signal, query }),
    placeholderData: (previous) => previous,
  });
}

/** One filing with the documents produced from it. Opened on demand. */
export function useFiling(filingId: string | undefined): UseQueryResult<FilingDetail> {
  return useQuery({
    queryKey: filingKeys.detail(filingId ?? ""),
    queryFn: ({ signal }) =>
      apiClient.get<FilingDetail>(FILING_ENDPOINTS.filing(filingId ?? ""), { signal }),
    enabled: filingId !== undefined && filingId !== "",
  });
}

/**
 * Every field a template may use.
 *
 * Served from the code that resolves them, so this list is the renderer's
 * actual capability rather than a second copy of it. Cached for the
 * session: it changes only when the application is redeployed.
 */
export function useFilingFields(): UseQueryResult<FilingFieldCatalogue> {
  return useQuery({
    queryKey: filingKeys.fields(),
    queryFn: ({ signal }) =>
      apiClient.get<FilingFieldCatalogue>(FILING_ENDPOINTS.fields, { signal }),
    staleTime: Infinity,
  });
}

export function useFilingTemplates(enabledOnly = false): UseQueryResult<FilingTemplatePage> {
  return useQuery({
    queryKey: filingKeys.templateList(enabledOnly),
    queryFn: ({ signal }) =>
      apiClient.get<FilingTemplatePage>(FILING_ENDPOINTS.templates, {
        signal,
        query: { enabled_only: enabledOnly },
      }),
  });
}

export function useTemplateVersions(
  code: string | undefined,
): UseQueryResult<FilingTemplateVersionPage> {
  return useQuery({
    queryKey: filingKeys.versions(code ?? ""),
    queryFn: ({ signal }) =>
      apiClient.get<FilingTemplateVersionPage>(FILING_ENDPOINTS.templateVersions(code ?? ""), {
        signal,
      }),
    enabled: code !== undefined && code !== "",
  });
}

// ── Mutations ────────────────────────────────────────────────────────

/**
 * Invalidate what a filing change can touch.
 *
 * Broad on purpose, as in the watchlist feature: a decision changes the
 * row, the detail, and who else's approval queue it appears in.
 */
function useFilingInvalidator(): (filingId?: string) => Promise<void> {
  const queryClient = useQueryClient();

  return async (filingId?: string): Promise<void> => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: filingKeys.lists() }),
      ...(filingId !== undefined
        ? [queryClient.invalidateQueries({ queryKey: filingKeys.detail(filingId) })]
        : []),
    ]);
  };
}

function useTemplateInvalidator(): (code?: string) => Promise<void> {
  const queryClient = useQueryClient();

  return async (code?: string): Promise<void> => {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: filingKeys.templates() }),
      ...(code !== undefined
        ? [queryClient.invalidateQueries({ queryKey: filingKeys.versions(code) })]
        : []),
    ]);
  };
}

export interface DraftFilingInput {
  readonly alertId: string;
  readonly filingType: FilingType;
  /** Blank falls back to the alert's approved narrative. */
  readonly narrativeText: string;
}

/**
 * Draft a filing on an alert.
 *
 * The response says whether the narrative came from the model, which the
 * approver needs: the guardrail checked the model's draft, not an
 * analyst's replacement text.
 */
export function useDraftFiling(): UseMutationResult<FilingDraftResult, Error, DraftFilingInput> {
  const invalidate = useFilingInvalidator();

  return useMutation({
    mutationFn: (input: DraftFilingInput) =>
      apiClient.post<FilingDraftResult>(FILING_ENDPOINTS.draft, {
        alert_id: input.alertId,
        filing_type: input.filingType,
        narrative_text: input.narrativeText,
      }),
    onSuccess: async (data) => {
      await invalidate(data.filing.id);
    },
  });
}

interface FilingResponse {
  readonly filing: Filing;
}

export interface FilingDecisionInput {
  readonly filingId: string;
  readonly reason: string;
}

/** Hand a draft to a second person. The drafter may do this themselves. */
export function useSubmitForApproval(): UseMutationResult<
  FilingResponse,
  Error,
  { readonly filingId: string }
> {
  const invalidate = useFilingInvalidator();

  return useMutation({
    mutationFn: (input: { readonly filingId: string }) =>
      apiClient.post<FilingResponse>(FILING_ENDPOINTS.submitForApproval(input.filingId), {}),
    onSuccess: async (_data, input) => {
      await invalidate(input.filingId);
    },
  });
}

/** The second signature. Refused for the person who drafted it. */
export function useApproveFiling(): UseMutationResult<FilingResponse, Error, FilingDecisionInput> {
  const invalidate = useFilingInvalidator();

  return useMutation({
    mutationFn: (input: FilingDecisionInput) =>
      apiClient.post<FilingResponse>(FILING_ENDPOINTS.approve(input.filingId), {
        reason: input.reason,
      }),
    onSuccess: async (_data, input) => {
      await invalidate(input.filingId);
    },
  });
}

/** Send a filing back. The reason is stored on the row, not only in the log. */
export function useRejectFiling(): UseMutationResult<FilingResponse, Error, FilingDecisionInput> {
  const invalidate = useFilingInvalidator();

  return useMutation({
    mutationFn: (input: FilingDecisionInput) =>
      apiClient.post<FilingResponse>(FILING_ENDPOINTS.reject(input.filingId), {
        reason: input.reason,
      }),
    onSuccess: async (_data, input) => {
      await invalidate(input.filingId);
    },
  });
}

export interface MarkSubmittedInput {
  readonly filingId: string;
  /** The regulator's own reference, when they have given one. */
  readonly regulatorAckRef: string;
}

/**
 * Record that the filing was transmitted.
 *
 * Transmission itself is out of scope — this system has no connection to
 * a regulator's intake — so this records a fact about something that
 * happened elsewhere. The screen has to say so, or somebody will press it
 * expecting it to send the document.
 */
export function useMarkSubmitted(): UseMutationResult<FilingResponse, Error, MarkSubmittedInput> {
  const invalidate = useFilingInvalidator();

  return useMutation({
    mutationFn: (input: MarkSubmittedInput) =>
      apiClient.post<FilingResponse>(FILING_ENDPOINTS.markSubmitted(input.filingId), {
        regulator_ack_ref: input.regulatorAckRef,
      }),
    onSuccess: async (_data, input) => {
      await invalidate(input.filingId);
    },
  });
}

export interface ExportFilingInput {
  readonly filingId: string;
  readonly format: ExportFormat;
}

/**
 * Produce the document, or return the one already produced.
 *
 * The second call for the same format returns the stored artefact
 * unchanged — the regulator holds the first one — so this is safe to
 * press twice and the UI need not guard against it.
 */
export function useExportFiling(): UseMutationResult<
  { readonly export: FilingExportRecord },
  Error,
  ExportFilingInput
> {
  const invalidate = useFilingInvalidator();

  return useMutation({
    mutationFn: (input: ExportFilingInput) =>
      apiClient.post<{ readonly export: FilingExportRecord }>(
        FILING_ENDPOINTS.export(input.filingId, input.format),
      ),
    onSuccess: async (_data, input) => {
      await invalidate(input.filingId);
    },
  });
}

/**
 * Fetch a produced document and hand it to the browser.
 *
 * Imperative rather than a hook: this is a one-shot side effect that the
 * server records as a download in its own right, and running it through
 * `useQuery` would mean a remount could repeat it.
 *
 * The bytes are hashed in the browser and checked against the checksum
 * the response carries. A mismatch means the document in the user's hands
 * is not the document the audit entry describes, which is worth refusing
 * loudly rather than saving quietly.
 *
 * `checked` is reported separately from `verified`, because the header is
 * only readable if the API exposes it to this origin. Treating an absent
 * header as a pass would make the check succeed on every download while
 * verifying nothing at all — the failure mode nobody notices.
 */
export async function downloadExport(
  filingId: string,
  format: ExportFormat,
): Promise<DownloadOutcome> {
  const document_ = await apiClient.fetchDocument(FILING_ENDPOINTS.export(filingId, format));
  const expected = document_.headers.get(CONTENT_SHA256_HEADER);
  const checked = expected !== null;
  const verified = !checked || (await sha256Hex(document_.blob)) === expected;

  const filename = document_.filename === "" ? `${filingId}.${format}` : document_.filename;
  if (verified) saveBlob(document_.blob, filename);
  return { filename, verified, checked };
}

/*
 * There is no hook to register a template.
 *
 * The backend has the endpoint, and one template exists for each of the
 * six (report, format) pairs the system supports — a seventh would be a
 * second template for an obligation that already has one, which the
 * database refuses. Offering a button that is always refused would be
 * worse than offering none.
 */

export interface RegisterTemplateInput {
  readonly code: string;
  readonly name: string;
  readonly filing_type: FilingType;
  readonly export_format: ExportFormat;
  readonly description: string;
}

/**
 * Register a new export template. Administrator only.
 *
 * A registered template produces nothing until a version is authored and
 * put in force by a second person, so this call is deliberately the small
 * half of the job: it reserves the code and the (report, format) pair and
 * nothing else. The table shows the new row as "not producing" until the
 * rest of that path is walked, which is the honest state and the one an
 * auditor would want to see.
 */
export function useRegisterTemplate(): UseMutationResult<
  { readonly template: FilingTemplate },
  Error,
  RegisterTemplateInput
> {
  const invalidate = useTemplateInvalidator();

  return useMutation({
    mutationFn: (input: RegisterTemplateInput) =>
      apiClient.post<{ readonly template: FilingTemplate }>(FILING_ENDPOINTS.templates, input),
    onSuccess: async (_data, input) => {
      await invalidate(input.code);
    },
  });
}

export interface SetTemplateEnabledInput {
  readonly code: string;
  readonly enabled: boolean;
  readonly reason: string;
}

/**
 * Put a template in or out of use.
 *
 * Needs a compliance officer in both directions. Switching one off stops
 * an obligation being met in that format, and the reason recorded here is
 * what explains the gap to whoever asks later.
 */
export function useSetTemplateEnabled(): UseMutationResult<
  { readonly template: FilingTemplate },
  Error,
  SetTemplateEnabledInput
> {
  const invalidate = useTemplateInvalidator();

  return useMutation({
    mutationFn: (input: SetTemplateEnabledInput) =>
      apiClient.patch<{ readonly template: FilingTemplate }>(
        FILING_ENDPOINTS.setTemplateEnabled(input.code),
        { enabled: input.enabled, reason: input.reason },
      ),
    onSuccess: async (_data, input) => {
      await invalidate(input.code);
    },
  });
}

export interface AuthorVersionInput {
  readonly code: string;
  readonly body: TemplateBody;
  readonly notes: string;
}

/**
 * Store a revision as pending. It renders nothing yet.
 *
 * A 422 from this call carries every problem the validator found, not
 * the first — the editor shows the list, because an author fixing a
 * template one error per round trip stops reading the errors.
 */
export function useAuthorVersion(): UseMutationResult<
  { readonly version: FilingTemplateVersion },
  Error,
  AuthorVersionInput
> {
  const invalidate = useTemplateInvalidator();

  return useMutation({
    mutationFn: (input: AuthorVersionInput) =>
      apiClient.post<{ readonly version: FilingTemplateVersion }>(
        FILING_ENDPOINTS.templateVersions(input.code),
        { body: input.body, notes: input.notes },
      ),
    onSuccess: async (_data, input) => {
      await invalidate(input.code);
    },
  });
}

export interface VersionDecisionInput {
  readonly versionId: string;
  readonly code: string;
  readonly reason: string;
}

/** Put a pending version in force. Refused for its author. */
export function useActivateTemplateVersion(): UseMutationResult<
  { readonly version: FilingTemplateVersion },
  Error,
  VersionDecisionInput
> {
  const invalidate = useTemplateInvalidator();

  return useMutation({
    mutationFn: (input: VersionDecisionInput) =>
      apiClient.post<{ readonly version: FilingTemplateVersion }>(
        FILING_ENDPOINTS.activateVersion(input.versionId),
        { reason: input.reason },
      ),
    onSuccess: async (_data, input) => {
      await invalidate(input.code);
    },
  });
}

/** Refuse a pending version. The row stays, with the reason on it. */
export function useRejectTemplateVersion(): UseMutationResult<
  { readonly version: FilingTemplateVersion },
  Error,
  VersionDecisionInput
> {
  const invalidate = useTemplateInvalidator();

  return useMutation({
    mutationFn: (input: VersionDecisionInput) =>
      apiClient.post<{ readonly version: FilingTemplateVersion }>(
        FILING_ENDPOINTS.rejectVersion(input.versionId),
        { reason: input.reason },
      ),
    onSuccess: async (_data, input) => {
      await invalidate(input.code);
    },
  });
}

export interface PreviewInput {
  readonly body: TemplateBody;
  readonly format: ExportFormat;
  /** A real filing, or omitted to render the built-in sample. */
  readonly filingId?: string | undefined;
}

export interface PreviewResult {
  readonly format: ExportFormat;
  readonly mediaType: string;
  /** The document as text. Empty for a PDF, which is shown as an object. */
  readonly text: string;
  /** An object URL for the PDF viewer. The caller revokes it. */
  readonly objectUrl: string;
  readonly usedSample: boolean;
  readonly substitutions: readonly string[];
}

/**
 * Render a template without storing anything.
 *
 * Reports whether the sample was used, because a template that renders
 * the fictional sample correctly can still fail on a real filing with an
 * incomplete KYC record — which is the case worth checking before a
 * version goes into force.
 */
export function usePreviewTemplate(): UseMutationResult<PreviewResult, Error, PreviewInput> {
  return useMutation({
    mutationFn: async (input: PreviewInput): Promise<PreviewResult> => {
      const response = await apiClient.fetchDocument(FILING_ENDPOINTS.preview, {
        method: "POST",
        body: {
          body: input.body,
          export_format: input.format,
          ...(input.filingId !== undefined ? { filing_id: input.filingId } : {}),
        },
      });
      const substitutions = (response.headers.get(PREVIEW_SUBSTITUTIONS_HEADER) ?? "")
        .split(",")
        .filter((entry) => entry !== "");

      return {
        format: input.format,
        mediaType: response.mediaType,
        // A PDF is bytes; everything else is text somebody can read.
        text: input.format === "pdf" ? "" : await response.blob.text(),
        objectUrl: input.format === "pdf" ? URL.createObjectURL(response.blob) : "",
        usedSample: response.headers.get(PREVIEW_SAMPLE_HEADER) === "true",
        substitutions,
      };
    },
  });
}

// ── The regulator's side ─────────────────────────────────────────────

/**
 * What has been reported and not answered.
 *
 * A separate query from the filing list rather than a filter on it: the
 * server computes `days_waiting` and `overdue` against its own clock and
 * the deadline stored at submission, and neither is derivable from a
 * filing row in the browser. It is also the one filing view that is a
 * worklist — it answers "who do we chase today?" — so it is polled on the
 * same cadence as the rest of the console rather than cached for the
 * session.
 */
export function useOutstandingFilings(overdueOnly = false): UseQueryResult<OutstandingFilingPage> {
  return useQuery({
    queryKey: filingKeys.outstanding(overdueOnly),
    queryFn: ({ signal }) =>
      apiClient.get<OutstandingFilingPage>(FILING_ENDPOINTS.outstanding, {
        signal,
        query: { overdue_only: overdueOnly },
      }),
    placeholderData: (previous) => previous,
  });
}

/**
 * Everything the regulator has said about one filing, oldest first.
 *
 * Append-only on the server, so this is a thread and not a current
 * value: a query followed by an acknowledgement is two entries, and the
 * first one is why the second took three weeks.
 */
export function useAcknowledgements(
  filingId: string | undefined,
): UseQueryResult<readonly FilingAcknowledgement[]> {
  return useQuery({
    queryKey: filingKeys.acknowledgements(filingId ?? ""),
    queryFn: async ({ signal }) => {
      const data = await apiClient.get<{
        readonly acknowledgements: readonly FilingAcknowledgement[];
      }>(FILING_ENDPOINTS.acknowledgements(filingId ?? ""), { signal });
      return data.acknowledgements;
    },
    enabled: filingId !== undefined && filingId !== "",
  });
}

export interface RecordAcknowledgementInput extends AcknowledgementDraft {
  readonly filingId: string;
}

/**
 * Log one response from the regulator.
 *
 * Invalidates three things, because one logged letter changes three
 * views: the thread it was added to, the filing row that now carries a
 * different `ack_state`, and the outstanding worklist the filing may
 * have just left. Both outstanding variants are invalidated by prefix —
 * the overdue-only list is a different cache entry with the same answer
 * to give.
 */
export function useRecordAcknowledgement(): UseMutationResult<
  { readonly acknowledgement: FilingAcknowledgement },
  Error,
  RecordAcknowledgementInput
> {
  const queryClient = useQueryClient();
  const invalidate = useFilingInvalidator();

  return useMutation({
    mutationFn: (input: RecordAcknowledgementInput) =>
      apiClient.post<{ readonly acknowledgement: FilingAcknowledgement }>(
        FILING_ENDPOINTS.acknowledgements(input.filingId),
        {
          state: input.state,
          received_at: input.received_at,
          reference: input.reference,
          note: input.note,
        },
      ),
    onSuccess: async (_data, input) => {
      await Promise.all([
        invalidate(input.filingId),
        queryClient.invalidateQueries({
          queryKey: filingKeys.acknowledgements(input.filingId),
        }),
        queryClient.invalidateQueries({
          queryKey: [...filingKeys.all, "outstanding"],
        }),
      ]);
    },
  });
}
