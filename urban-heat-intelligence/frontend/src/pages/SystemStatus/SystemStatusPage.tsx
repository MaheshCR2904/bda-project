import { RefreshCw, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { fetchSystemStatus } from "../../api/health";
import { verifyIngestionChecksums } from "../../api/ingestion";
import { EmptyBlockedState } from "../../components/common/EmptyBlockedState";
import { LoadingSkeleton } from "../../components/common/LoadingSkeleton";
import { StatusBadge } from "../../components/common/StatusBadge";
import { useApiQuery } from "../../hooks/useApiQuery";
import { useDashboard } from "../../hooks/useDashboardContext";
import type { IntegrityVerifyResponse } from "../../types/api";
import { formatUtcTimestamp } from "../../utils/formatters";

export function SystemStatusPage() {
  const {
    city,
    refreshTick,
    root,
    health,
    analyticsStatus,
    coolingStatus,
    error,
    refreshAll,
  } = useDashboard();

  const [infraNonce, setInfraNonce] = useState(0);
  const [verifyLoading, setVerifyLoading] = useState(false);
  const [verifyError, setVerifyError] = useState<string | null>(null);
  const [verifyResult, setVerifyResult] = useState<IntegrityVerifyResponse | null>(null);

  const sysQuery = useApiQuery(
    (signal) => fetchSystemStatus(city, infraNonce > 0 || refreshTick > 0, signal),
    [city, refreshTick, infraNonce]
  );

  const handleRunVerify = async () => {
    setVerifyLoading(true);
    setVerifyError(null);
    try {
      const res = await verifyIngestionChecksums(city, true);
      setVerifyResult(res);
    } catch (err) {
      setVerifyError(
        err instanceof Error ? err.message : "Explicit dataset SHA-256 verification failed."
      );
    } finally {
      setVerifyLoading(false);
    }
  };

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

  const sysData = sysQuery.data;
  const deps = sysData?.geospatial.dependencies ?? analyticsStatus?.dependency_status ?? {};

  return (
    <div className="space-y-5">
      <section className="rounded-xl border border-gis-border bg-gis-panel/90 p-5 shadow-panel">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-gis-text">Backend Runtime &amp; Interpreter</h2>
          <button
            type="button"
            onClick={() => setInfraNonce((n) => n + 1)}
            disabled={sysQuery.loading}
            className="inline-flex items-center gap-1.5 rounded-lg border border-gis-border bg-gis-elevated px-2.5 py-1 text-xs text-gis-text hover:border-gis-accent disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${sysQuery.loading ? "animate-spin" : ""}`} />
            Refresh Infra Checks
          </button>
        </div>

        <dl className="mt-3 grid grid-cols-1 gap-3 text-xs sm:grid-cols-2 lg:grid-cols-4">
          <div className="rounded-lg border border-gis-border bg-gis-surface/80 p-3">
            <dt className="text-gis-muted">FastAPI Status</dt>
            <dd className="mt-1">
              <StatusBadge status={health?.status ?? "unavailable"} />
            </dd>
          </div>
          <div className="rounded-lg border border-gis-border bg-gis-surface/80 p-3">
            <dt className="text-gis-muted">Environment / OS</dt>
            <dd className="mt-1 font-mono text-gis-text">
              {health?.environment ?? "Unknown"} ·{" "}
              {sysData?.backend.is_wsl
                ? "WSL2 Ubuntu"
                : sysData?.backend.platform_system ?? "Host"}
            </dd>
          </div>
          <div className="rounded-lg border border-gis-border bg-gis-surface/80 p-3">
            <dt className="text-gis-muted">Python Version</dt>
            <dd className="mt-1 font-mono text-gis-text">
              {sysData?.backend.python_version ?? health?.python_version ?? "Unknown"}
            </dd>
          </div>
          <div className="rounded-lg border border-gis-border bg-gis-surface/80 p-3">
            <dt className="text-gis-muted">API Timestamp</dt>
            <dd className="mt-1 font-mono text-[11px] text-gis-text">
              {formatUtcTimestamp(health?.timestamp_utc)}
            </dd>
          </div>
        </dl>

        {sysData?.backend.python_executable && (
          <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-gis-border bg-gis-surface/70 px-3 py-2 text-xs">
            <span className="font-mono text-gis-muted">
              Interpreter: <span className="text-gis-text">{sysData.backend.python_executable}</span>
            </span>
            <StatusBadge
              status={sysData.backend.runtime_matches_intended_wsl ? "ok" : "warning"}
              label={
                sysData.backend.runtime_matches_intended_wsl
                  ? "Intended WSL2 spark-py312"
                  : `Expected ${sysData.backend.expected_wsl_venv}`
              }
            />
          </div>
        )}

        {root && (
          <p className="mt-3 text-xs text-gis-muted">
            Active Backend Phase: <span className="text-gis-text">{root.phase}</span> (v
            {root.version})
          </p>
        )}
      </section>

      {sysQuery.loading && !sysData ? (
        <LoadingSkeleton cards={2} />
      ) : (
        <>
          <section className="rounded-xl border border-gis-border bg-gis-panel/90 p-5 shadow-panel">
            <h2 className="text-sm font-semibold text-gis-text">
              Big Data Infrastructure &amp; Boundary Status
            </h2>
            <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-2 lg:grid-cols-4">
              <div className="rounded-lg border border-gis-border bg-gis-surface/80 p-3 text-xs">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-gis-text">MongoDB Atlas</span>
                  <StatusBadge
                    status={sysData?.infrastructure.mongodb?.status ?? "not_configured"}
                  />
                </div>
                <p className="mt-1.5 text-gis-muted">
                  {sysData?.infrastructure.mongodb?.message ??
                    "MONGODB_URI not configured."}
                </p>
              </div>

              <div className="rounded-lg border border-gis-border bg-gis-surface/80 p-3 text-xs">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-gis-text">Hadoop HDFS</span>
                  <StatusBadge status={sysData?.infrastructure.hdfs.status ?? "unavailable"} />
                </div>
                <p className="mt-1.5 text-gis-muted">
                  {sysData?.infrastructure.hdfs.message ?? "HDFS diagnostic pending."}
                </p>
              </div>

              <div className="rounded-lg border border-gis-border bg-gis-surface/80 p-3 text-xs">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-gis-text">Apache Spark / PySpark</span>
                  <StatusBadge status={sysData?.infrastructure.spark.status ?? "unavailable"} />
                </div>
                <p className="mt-1.5 text-gis-muted">
                  {sysData?.infrastructure.spark.message ?? "Spark diagnostic pending."}
                </p>
              </div>

              <div className="rounded-lg border border-gis-border bg-gis-surface/80 p-3 text-xs">
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-gis-text">City Boundary ({city})</span>
                  <StatusBadge
                    status={sysData?.boundary.available ? "available" : "unavailable"}
                    label={
                      sysData?.boundary.available
                        ? `${sysData.boundary.feature_count} wards`
                        : "Unavailable"
                    }
                  />
                </div>
                <p className="mt-1.5 text-gis-muted">
                  {sysData?.boundary.available
                    ? `${sysData.boundary.dataset_name} (${sysData.boundary.crs})`
                    : sysData?.boundary.error ?? "Boundary not loaded."}
                </p>
              </div>
            </div>
          </section>

          <section className="rounded-xl border border-gis-border bg-gis-panel/90 p-5 shadow-panel">
            <h2 className="text-sm font-semibold text-gis-text">
              Geospatial Dependencies (Active Backend Runtime)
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
                      label={installed ? "Installed" : "Missing in runtime"}
                    />
                  </div>
                </div>
              ))}
            </div>
          </section>
        </>
      )}

      <section className="rounded-xl border border-gis-border bg-gis-panel/90 p-5 shadow-panel">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-sm font-semibold text-gis-text">
              Dataset Registry &amp; Explicit Integrity Verification
            </h2>
            <p className="mt-0.5 text-xs text-gis-muted">
              Ordinary page loads reuse cached metadata without hashing 2.1 GB files. Trigger an
              explicit SHA-256 check below when needed.
            </p>
          </div>
          <button
            type="button"
            onClick={handleRunVerify}
            disabled={verifyLoading}
            className="inline-flex items-center gap-1.5 rounded-lg border border-gis-accent/50 bg-gis-accent/15 px-3 py-1.5 text-xs font-medium text-gis-accent hover:bg-gis-accent/25 disabled:opacity-50"
          >
            <ShieldCheck className="h-3.5 w-3.5" />
            {verifyLoading ? "Verifying SHA-256..." : "Verify Dataset SHA-256"}
          </button>
        </div>

        {verifyError && <p className="mt-2 text-xs text-rose-300">{verifyError}</p>}

        {verifyResult && (
          <div className="mt-3 space-y-2 rounded-lg border border-gis-border bg-gis-surface/80 p-3 text-xs">
            <div className="flex items-center justify-between">
              <span className="text-gis-muted">
                Verified {verifyResult.total_datasets} recorded dataset(s) (force_rehash=
                {String(verifyResult.force_rehash)})
              </span>
              <StatusBadge
                status={verifyResult.all_verified ? "validated" : "warning"}
                label={verifyResult.all_verified ? "All Checksums Match" : "Check Details"}
              />
            </div>
            <ul className="space-y-1">
              {verifyResult.datasets.map((d) => (
                <li
                  key={`${d.dataset_source}-${d.dataset_name}`}
                  className="flex flex-wrap items-center justify-between gap-2 font-mono text-[11px]"
                >
                  <span className="text-gis-text">{d.dataset_name}</span>
                  <span className={d.verified ? "text-emerald-300" : "text-amber-300"}>
                    {d.verified ? "SHA-256 OK" : d.reason ?? "Failed"}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        )}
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
