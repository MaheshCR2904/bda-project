import { EmptyBlockedState } from "../../components/common/EmptyBlockedState";
import { StatusBadge } from "../../components/common/StatusBadge";
import { useDashboard } from "../../hooks/useDashboardContext";
import { formatUtcTimestamp } from "../../utils/formatters";

export function SystemStatusPage() {
  const {
    city,
    root,
    health,
    analyticsStatus,
    coolingStatus,
    error,
    refreshAll,
  } = useDashboard();

  if (error) {
    return (
      <EmptyBlockedState
        title="FastAPI Backend Offline"
        status="error"
        summary={error.message}
        onRetry={refreshAll}
      />
    );
  }

  const deps = analyticsStatus?.dependency_status ?? {};

  return (
    <div className="space-y-5">
      <section className="rounded-xl border border-gis-border bg-gis-panel/90 p-5 shadow-panel">
        <h2 className="text-sm font-semibold text-gis-text">Backend Service Health</h2>
        <dl className="mt-3 grid grid-cols-1 gap-3 text-xs sm:grid-cols-2 lg:grid-cols-4">
          <div className="rounded-lg border border-gis-border bg-gis-surface/80 p-3">
            <dt className="text-gis-muted">FastAPI Status</dt>
            <dd className="mt-1">
              <StatusBadge status={health?.status ?? "unavailable"} />
            </dd>
          </div>
          <div className="rounded-lg border border-gis-border bg-gis-surface/80 p-3">
            <dt className="text-gis-muted">Environment</dt>
            <dd className="mt-1 font-mono text-gis-text">{health?.environment ?? "Unknown"}</dd>
          </div>
          <div className="rounded-lg border border-gis-border bg-gis-surface/80 p-3">
            <dt className="text-gis-muted">Python Runtime</dt>
            <dd className="mt-1 font-mono text-gis-text">
              {health?.python_version ?? "Unknown"}
            </dd>
          </div>
          <div className="rounded-lg border border-gis-border bg-gis-surface/80 p-3">
            <dt className="text-gis-muted">API Timestamp</dt>
            <dd className="mt-1 font-mono text-[11px] text-gis-text">
              {formatUtcTimestamp(health?.timestamp_utc)}
            </dd>
          </div>
        </dl>
        {root && (
          <p className="mt-3 text-xs text-gis-muted">
            Active Backend Phase: <span className="text-gis-text">{root.phase}</span> (v
            {root.version})
          </p>
        )}
      </section>

      <section className="rounded-xl border border-gis-border bg-gis-panel/90 p-5 shadow-panel">
        <h2 className="text-sm font-semibold text-gis-text">
          Geospatial Dependencies (Reported by Backend Runtime)
        </h2>
        <div className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          {Object.entries(deps).map(([pkg, installed]) => (
            <div
              key={pkg}
              className="rounded-lg border border-gis-border bg-gis-surface/80 p-3 text-xs"
            >
              <span className="font-mono text-gis-text">{pkg}</span>
              <div className="mt-1.5">
                <StatusBadge
                  status={installed ? "ok" : "unavailable"}
                  label={installed ? "Installed" : "Not in API Python"}
                />
              </div>
            </div>
          ))}
        </div>
        <p className="mt-3 text-xs text-gis-muted">
          Note: FastAPI runs on Windows Python ({health?.python_version ?? "3.14"}), whereas
          Hadoop HDFS 3.3.6, Apache Spark 3.5.10, and geospatial wheels run inside Ubuntu WSL2
          (/home/mahi/.venvs/spark-py312). FastAPI responsiveness does not imply HDFS or Spark
          daemons are currently started.
        </p>
      </section>

      <section className="rounded-xl border border-gis-border bg-gis-panel/90 p-5 shadow-panel">
        <h2 className="text-sm font-semibold text-gis-text">
          Real-Data Activation Gate ({city})
        </h2>
        <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div className="rounded-lg border border-gis-border bg-gis-surface/80 p-3 text-xs">
            <span className="text-gis-muted">Phase 4/5 Analytics Gate</span>
            <div className="mt-1.5">
              <StatusBadge status={analyticsStatus?.status ?? "blocked"} />
            </div>
          </div>
          <div className="rounded-lg border border-gis-border bg-gis-surface/80 p-3 text-xs">
            <span className="text-gis-muted">Phase 6 Cooling Priority Gate</span>
            <div className="mt-1.5">
              <StatusBadge status={coolingStatus?.status ?? "blocked"} />
            </div>
          </div>
        </div>
        {(coolingStatus?.blockers ?? analyticsStatus?.blockers ?? []).length > 0 && (
          <ul className="mt-3 list-disc space-y-1 pl-5 text-xs text-amber-200">
            {(coolingStatus?.blockers ?? analyticsStatus?.blockers ?? []).map((b, i) => (
              <li key={i}>{b}</li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
