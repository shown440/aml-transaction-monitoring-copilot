/**
 * Case-file hooks. Every call this feature makes lives here.
 *
 * Two properties worth stating.
 *
 * **A download is a mutation, not a query.** It transfers a customer's
 * document and writes an audit entry naming the reader, so it must happen
 * exactly when somebody clicks. A query would be retried on window focus,
 * deduplicated across components and possibly fired on mount — and each
 * of those would be another recorded read of customer material by
 * somebody who did not ask for it.
 *
 * **Nothing here polls.** A case file changes when the people working it
 * change it, and a panel that refetched itself would show a colleague's
 * note arriving without saying so.
 */

import {
  useMutation,
  useQuery,
  useQueryClient,
  type UseMutationResult,
  type UseQueryResult,
} from "@tanstack/react-query";

import { CASE_ENDPOINTS } from "@/features/casework/constants/api-endpoints";
import { apiClient, type DocumentResponse } from "@/shared/api/client";
import type {
  CaseAttachment,
  CaseFile,
  CaseNote,
  CaseNoteDraft,
  CaseVocabulary,
} from "@/shared/types/domain";

// ── Query keys ───────────────────────────────────────────────────────

export const caseKeys = {
  all: ["cases"] as const,
  kinds: () => [...caseKeys.all, "kinds"] as const,
  file: (alertId: string) => [...caseKeys.all, "file", alertId] as const,
} as const;

// ── Queries ──────────────────────────────────────────────────────────

/**
 * The vocabularies, from the server.
 *
 * Cached for the session: these are database enums, and they change when
 * the backend is deployed rather than while somebody has a case open.
 */
export function useCaseVocabulary(): UseQueryResult<CaseVocabulary> {
  return useQuery({
    queryKey: caseKeys.kinds(),
    queryFn: ({ signal }) => apiClient.get<CaseVocabulary>(CASE_ENDPOINTS.kinds, { signal }),
    staleTime: Number.POSITIVE_INFINITY,
  });
}

export function useCaseFile(alertId: string): UseQueryResult<CaseFile> {
  return useQuery({
    queryKey: caseKeys.file(alertId),
    queryFn: ({ signal }) => apiClient.get<CaseFile>(CASE_ENDPOINTS.caseFile(alertId), { signal }),
  });
}

// ── Mutations ────────────────────────────────────────────────────────

function useCaseInvalidator(alertId: string): () => Promise<void> {
  const queryClient = useQueryClient();
  return () => queryClient.invalidateQueries({ queryKey: caseKeys.file(alertId) });
}

export function useAddNote(
  alertId: string,
): UseMutationResult<{ readonly note: CaseNote }, Error, CaseNoteDraft> {
  const invalidate = useCaseInvalidator(alertId);
  return useMutation({
    mutationFn: (draft) =>
      apiClient.post<{ readonly note: CaseNote }>(CASE_ENDPOINTS.notes(alertId), draft),
    onSuccess: () => invalidate(),
  });
}

export function useRetractNote(
  alertId: string,
): UseMutationResult<
  { readonly note: CaseNote },
  Error,
  { readonly noteId: string; readonly reason: string }
> {
  const invalidate = useCaseInvalidator(alertId);
  return useMutation({
    mutationFn: ({ noteId, reason }) =>
      apiClient.post<{ readonly note: CaseNote }>(CASE_ENDPOINTS.retractNote(noteId), { reason }),
    onSuccess: () => invalidate(),
  });
}

export function useAddAttachment(
  alertId: string,
): UseMutationResult<
  { readonly attachment: CaseAttachment },
  Error,
  { readonly file: File; readonly kind: string; readonly description: string }
> {
  const invalidate = useCaseInvalidator(alertId);
  return useMutation({
    mutationFn: ({ file, kind, description }) => {
      // Multipart, not a base64 field in JSON: a third more bytes in
      // transit and the browser's own file picker made useless.
      const form = new FormData();
      form.append("file", file);
      form.append("kind", kind);
      form.append("description", description);
      return apiClient.upload<{ readonly attachment: CaseAttachment }>(
        CASE_ENDPOINTS.attachments(alertId),
        form,
      );
    },
    onSuccess: () => invalidate(),
  });
}

export function useWithdrawAttachment(
  alertId: string,
): UseMutationResult<
  { readonly attachment: CaseAttachment },
  Error,
  { readonly attachmentId: string; readonly reason: string }
> {
  const invalidate = useCaseInvalidator(alertId);
  return useMutation({
    mutationFn: ({ attachmentId, reason }) =>
      apiClient.post<{ readonly attachment: CaseAttachment }>(
        CASE_ENDPOINTS.withdraw(attachmentId),
        { reason },
      ),
    onSuccess: () => invalidate(),
  });
}

/**
 * Fetch a document's bytes.
 *
 * Returns the blob and its headers rather than saving the file here: the
 * component decides what to do with it, and the digest header is worth
 * showing next to the one the metadata reported.
 */
export function useDownloadAttachment(): UseMutationResult<DocumentResponse, Error, string> {
  return useMutation({
    mutationFn: (attachmentId) => apiClient.fetchDocument(CASE_ENDPOINTS.content(attachmentId)),
  });
}
