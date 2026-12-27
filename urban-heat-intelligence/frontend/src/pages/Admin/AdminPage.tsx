import { RefreshCw, Shield } from "lucide-react";
import { useState } from "react";
import {
  adminListAuditLogs,
  adminListUsers,
  adminUpdateUserRole,
  adminUpdateUserStatus,
} from "../../api/auth";
import { normalizeApiError } from "../../api/client";
import { EmptyBlockedState } from "../../components/common/EmptyBlockedState";
import { LoadingSkeleton } from "../../components/common/LoadingSkeleton";
import { StatusBadge } from "../../components/common/StatusBadge";
import { useApiQuery } from "../../hooks/useApiQuery";
import { useAuth } from "../../hooks/useAuth";
import { useDashboard } from "../../hooks/useDashboardContext";
import type { UserRole } from "../../types/api";
import { formatUtcTimestamp } from "../../utils/formatters";

export function AdminPage() {
  const { user: currentUser } = useAuth();
  const { refreshTick } = useDashboard();
  const [actionMsg, setActionMsg] = useState<string | null>(null);
  const [localNonce, setLocalNonce] = useState(0);

  const adminQuery = useApiQuery(
    async () => {
      const [usersResp, auditResp] = await Promise.all([
        adminListUsers({ limit: 100 }),
        adminListAuditLogs({ limit: 50 }),
      ]);
      return { usersResp, auditResp };
    },
    [refreshTick, localNonce]
  );

  const handleRoleChange = async (userId: string, role: UserRole) => {
    setActionMsg(null);
    try {
      await adminUpdateUserRole(userId, role);
      setActionMsg(`Updated role to '${role}'.`);
      setLocalNonce((n) => n + 1);
    } catch (err) {
      setActionMsg(normalizeApiError(err).message);
    }
  };

  const handleStatusToggle = async (
    userId: string,
    currentStatus: "active" | "deactivated"
  ) => {
    setActionMsg(null);
    const nextStatus = currentStatus === "active" ? "deactivated" : "active";
    try {
      await adminUpdateUserStatus(userId, nextStatus);
      setActionMsg(`Account updated to '${nextStatus}'.`);
      setLocalNonce((n) => n + 1);
    } catch (err) {
      setActionMsg(normalizeApiError(err).message);
    }
  };

  if (adminQuery.loading && !adminQuery.data) {
    return <LoadingSkeleton cards={4} />;
  }

  if (adminQuery.error) {
    return (
      <EmptyBlockedState
        title="Unable to load administrator console"
        status="error"
        summary={adminQuery.error.message}
        onRetry={adminQuery.refetch}
      />
    );
  }

  const users = adminQuery.data?.usersResp.users ?? [];
  const logs = adminQuery.data?.auditResp.events ?? [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-gis-border bg-gis-panel/90 p-4 shadow-panel">
        <div className="flex items-center gap-2.5">
          <Shield className="h-5 w-5 text-gis-accent" aria-hidden="true" />
          <div>
            <h2 className="text-sm font-semibold text-gis-text">
              Administration &amp; Security Audit Console
            </h2>
            <p className="text-xs text-gis-muted">
              Role assignments and account status changes are restricted to Admins and logged.
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={() => setLocalNonce((n) => n + 1)}
          className="inline-flex items-center gap-1.5 rounded-lg border border-gis-border bg-gis-elevated px-3 py-1.5 text-xs text-gis-text hover:border-gis-accent"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          Refresh Admin Data
        </button>
      </div>

      {actionMsg && (
        <div className="rounded-lg border border-gis-accent/40 bg-gis-accent/10 px-4 py-2 text-xs text-gis-accent">
          {actionMsg}
        </div>
      )}

      <section className="overflow-x-auto rounded-xl border border-gis-border bg-gis-panel/90 shadow-panel">
        <div className="border-b border-gis-border px-4 py-3">
          <h3 className="text-sm font-semibold text-gis-text">
            Registered Users ({adminQuery.data?.usersResp.total ?? users.length})
          </h3>
        </div>
        <table className="w-full text-left text-xs">
          <thead className="border-b border-gis-border bg-gis-surface text-gis-muted">
            <tr>
              <th className="px-4 py-3">Name</th>
              <th className="px-4 py-3">Email</th>
              <th className="px-4 py-3">Role</th>
              <th className="px-4 py-3">Status</th>
              <th className="px-4 py-3">Action</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-gis-border">
            {users.map((u) => {
              const isSelf = currentUser?.id === u.id;
              return (
                <tr key={u.id} className="hover:bg-gis-elevated/40">
                  <td className="px-4 py-2.5 text-gis-text">{u.full_name}</td>
                  <td className="px-4 py-2.5 font-mono text-gis-muted">{u.email}</td>
                  <td className="px-4 py-2.5">
                    <select
                      aria-label={`Role for ${u.email}`}
                      value={u.role}
                      disabled={isSelf}
                      onChange={(e) => handleRoleChange(u.id, e.target.value as UserRole)}
                      className="rounded border border-gis-border bg-gis-surface px-2 py-1 text-xs text-gis-text disabled:opacity-50"
                    >
                      <option value="standard_user">standard_user</option>
                      <option value="analyst">analyst</option>
                      <option value="admin">admin</option>
                    </select>
                  </td>
                  <td className="px-4 py-2.5">
                    <StatusBadge
                      status={u.account_status === "active" ? "validated" : "failed"}
                      label={u.account_status}
                    />
                  </td>
                  <td className="px-4 py-2.5">
                    <button
                      type="button"
                      disabled={isSelf}
                      onClick={() => handleStatusToggle(u.id, u.account_status)}
                      className="rounded border border-gis-border px-2.5 py-1 text-[11px] text-gis-text hover:border-gis-accent disabled:opacity-40"
                    >
                      {u.account_status === "active" ? "Deactivate" : "Activate"}
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </section>

      <section className="overflow-x-auto rounded-xl border border-gis-border bg-gis-panel/90 shadow-panel">
        <div className="border-b border-gis-border px-4 py-3">
          <h3 className="text-sm font-semibold text-gis-text">
            Recent Security Audit Logs ({logs.length})
          </h3>
        </div>
        <table className="w-full text-left text-xs">
          <thead className="border-b border-gis-border bg-gis-surface text-gis-muted">
            <tr>
              <th className="px-4 py-3">Timestamp</th>
              <th className="px-4 py-3">Action</th>
              <th className="px-4 py-3">User ID</th>
              <th className="px-4 py-3">Outcome</th>
              <th className="px-4 py-3">Details</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-gis-border">
            {logs.map((ev) => (
              <tr key={ev.id} className="hover:bg-gis-elevated/40">
                <td className="px-4 py-2 font-mono text-[11px] text-gis-muted">
                  {formatUtcTimestamp(ev.timestamp)}
                </td>
                <td className="px-4 py-2 font-mono text-gis-accent">{ev.action}</td>
                <td className="px-4 py-2 font-mono text-[11px] text-gis-muted">
                  {ev.user_id ?? "anonymous"}
                </td>
                <td className="px-4 py-2">
                  <StatusBadge
                    status={ev.success ? "ok" : "failed"}
                    label={ev.success ? "success" : "denied"}
                  />
                </td>
                <td className="px-4 py-2 font-mono text-[11px] text-gis-muted">
                  {JSON.stringify(ev.details)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
    </div>
  );
}
