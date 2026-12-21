/**
 * The lists, with the controls that load and govern them.
 *
 * The banner is not decoration. "Screening is on" and "a list is being
 * screened" are different claims, and a deployment can easily have the
 * rule enabled with no list in force — which screens nothing and looks
 * fine on every other screen. So this tab says so at the top, in the one
 * place somebody would look to find out.
 */

import { Alert, Button } from "antd";
import { useState } from "react";
import type { ReactNode } from "react";

import { useWatchlists } from "@/features/watchlists/api/watchlists.queries";
import { CreateWatchlistModal } from "@/features/watchlists/components/CreateWatchlistModal";
import { UploadVersionModal } from "@/features/watchlists/components/UploadVersionModal";
import { VersionsDrawer } from "@/features/watchlists/components/VersionsDrawer";
import { WatchlistTable } from "@/features/watchlists/components/WatchlistTable";
import { RoleGuard } from "@/shared/components/RoleGuard";
import { EmptyState, ErrorState, TableSkeleton } from "@/shared/components/states";
import { rolesAtLeast } from "@/shared/types/domain";

export function WatchlistsTab(): ReactNode {
  const watchlists = useWatchlists();
  const [creating, setCreating] = useState(false);
  const [uploadFor, setUploadFor] = useState<string | undefined>(undefined);
  const [versionsFor, setVersionsFor] = useState<string | undefined>(undefined);

  if (watchlists.isPending) return <TableSkeleton rows={4} />;
  if (watchlists.isError) {
    return (
      <ErrorState
        error={watchlists.error}
        onRetry={() => {
          void watchlists.refetch();
        }}
      />
    );
  }

  const lists = watchlists.data.watchlists;
  const screening = lists.filter((row) => row.is_enabled && row.current_version > 0);

  return (
    <div className="flex flex-col gap-4">
      <Alert
        type={screening.length === 0 ? "warning" : "info"}
        showIcon
        message={
          screening.length === 0
            ? "No list is in force, so no name is being screened"
            : `${String(screening.length)} of ${String(lists.length)} lists are being screened`
        }
        description={
          screening.length === 0
            ? "Rule R009 is configured and will stay silent: an unconsulted list is unknown, not a clean result. Register a list and have a second person activate an uploaded version."
            : "Names are compared against every enabled list that has an active version, resolved at the screening run's reference time — so replaying an old alert screens the list as it stood then."
        }
        action={
          <RoleGuard allowedRoles={rolesAtLeast("admin")} fallback={null}>
            <Button
              size="small"
              type="primary"
              onClick={() => {
                setCreating(true);
              }}
            >
              Register a list
            </Button>
          </RoleGuard>
        }
      />

      {lists.length === 0 ? (
        <EmptyState description="No watchlist has been registered yet." />
      ) : (
        <WatchlistTable watchlists={lists} onVersions={setVersionsFor} onUpload={setUploadFor} />
      )}

      <CreateWatchlistModal
        open={creating}
        onClose={() => {
          setCreating(false);
        }}
      />
      <UploadVersionModal
        code={uploadFor}
        maxUploadBytes={watchlists.data.max_upload_bytes}
        onClose={() => {
          setUploadFor(undefined);
        }}
      />
      <VersionsDrawer
        code={versionsFor}
        onClose={() => {
          setVersionsFor(undefined);
        }}
      />
    </div>
  );
}
