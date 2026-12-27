import { fetchIngestionDatasets, fetchIngestionReport, fetchIngestionSources } from "../../api/ingestion";
import { EmptyBlockedState } from "../../components/common/EmptyBlockedState";
import { LoadingSkeleton } from "../../components/common/LoadingSkeleton";
import { StatusBadge } from "../../components/common/StatusBadge";
import { useApiQuery } from "../../hooks/useApiQuery";
import { useDashboard } from "../../hooks/useDashboardContext";
import { formatBytes, formatUtcTimestamp } from "../../utils/formatters";

export function DataSourcesPage() {
  const { city, refreshTick } = useDashboard();
  const query = useApiQuery(
    async (signal) => {
      const [sources, datasets, report] = await Promise.all([
        fetchIngestionSources(city, signal),
        fetchIngestionDatasets({ city }, signal),
        fetchIngestionReport(city, signal),
      ]);
      return { sources, datasets, report };
    },
    [city, refreshTick]
  );

  if (query.loading) return <LoadingSkeleton cards={5} />;
  if (query.error) {
    return (
      <EmptyBlockedState
        title="Failed to load ingestion sources"
        status="error"
        summary={query.error.message}
        onRetry={query.refetch}
      />
    );
  }

  const sources = query.data?.sources.sources ?? [];
  const datasets = query.data?.datasets.datasets ?? [];
  const dlCounts = query.data?.report.download_status_counts ?? {};
  const valCounts = query.data?.report.validation_status_counts ?? {};

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
        {["downloaded", "skipped", "failed", "unavailable"].map((key) => (
          <div
            key={key}
            className="rounded-xl border border-gis-border bg-gis-panel/90 p-3 text-xs"
          >
            <span className="uppercase text-gis-muted">{key}</span>
            <p className="mt-1 font-mono text-lg text-gis-text">{dlCounts[key] ?? 0}</p>
          </div>
        ))}
        <div className="rounded-xl border border-gis-border bg-gis-panel/90 p-3 text-xs">
          <span className="uppercase text-emerald-300">Validated</span>
          <p className="mt-1 font-mono text-lg text-emerald-300">
            {valCounts.validated ?? 0}
          </p>
        </div>
      </div>

      <section className="overflow-x-auto rounded-xl border border-gis-border bg-gis-panel/90 shadow-panel">
        <div className="border-b border-gis-border px-4 py-3">
          <h2 className="text-sm font-semibold text-gis-text">
            Configured Ingestion Adapters ({city})
          </h2>
        </div>
        <table className="w-full text-left text-xs">
          <thead className="border-b border-gis-border bg-gis-surface text-gis-muted">
            <tr>
              <th className="px-4 py-3">Source</th>
              <th className="px-4 py-3">Official Product</th>
              <th className="px-4 py-3">Resolution</th>
              <th className="px-4 py-3">Auth</th>
              <th className="px-4 py-3">Readiness</th>
              <th className="px-4 py-3">Blockers</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-gis-border">
            {sources.map((src) => (
              <tr key={src.source_name} className="hover:bg-gis-elevated/40">
                <td className="px-4 py-3 font-mono font-semibold text-gis-accent">
                  {src.source_name}
                </td>
                <td className="px-4 py-3 text-gis-text">
                  <div>{src.official_product}</div>
                  <div className="text-[11px] text-gis-subtle">{src.provider}</div>
                </td>
                <td className="px-4 py-3 text-gis-muted">
                  <div>{src.spatial_resolution ?? "Variable"}</div>
                  <div className="text-[11px] text-gis-subtle">
                    {src.temporal_resolution ?? "Snapshot"}
                  </div>
                </td>
                <td className="px-4 py-3">
                  <StatusBadge
                    status={src.credentials_configured ? "ok" : "warning"}
                    label={
                      src.requires_auth
                        ? src.credentials_configured
                          ? "Configured"
                          : "Missing"
                        : "Public"
                    }
                  />
                </td>
                <td className="px-4 py-3">
                  <StatusBadge
                    status={src.ready_for_city ? "ready" : "blocked"}
                    label={src.ready_for_city ? "Ready" : "Unavailable"}
                  />
                </td>
                <td className="px-4 py-3 text-[11px] text-gis-muted">
                  {src.blockers.length > 0 ? src.blockers.join(" ") : "None"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>

      <section className="rounded-xl border border-gis-border bg-gis-panel/90 p-5 shadow-panel">
        <h2 className="text-sm font-semibold text-gis-text">
          Recorded Dataset Metadata Inventory ({datasets.length})
        </h2>
        {datasets.length === 0 ? (
          <p className="mt-2 text-xs text-gis-muted">
            No datasets have been downloaded or validated yet. Use{" "}
            <code className="font-mono text-gis-accent">python -m ingestion --list-sources</code>{" "}
            after configuring verified boundaries and provider credentials.
          </p>
        ) : (
          <div className="mt-3 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-gis-border text-gis-muted">
                <tr>
                  <th className="py-2 pr-4">Dataset</th>
                  <th className="py-2 pr-4">Format</th>
                  <th className="py-2 pr-4">Size</th>
                  <th className="py-2 pr-4">SHA-256</th>
                  <th className="py-2 pr-4">Status</th>
                  <th className="py-2">Timestamp</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gis-border">
                {datasets.map((ds) => (
                  <tr key={`${ds.dataset_source}-${ds.dataset_name}`}>
                    <td className="py-2 pr-4 font-mono">{ds.dataset_name}</td>
                    <td className="py-2 pr-4">{ds.file_format ?? "unknown"}</td>
                    <td className="py-2 pr-4 font-mono">{formatBytes(ds.file_size_bytes)}</td>
                    <td className="py-2 pr-4 font-mono text-[11px]">
                      {ds.sha256_checksum ? `${ds.sha256_checksum.slice(0, 12)}…` : "none"}
                    </td>
                    <td className="py-2 pr-4">
                      <StatusBadge status={ds.validation_status} />
                    </td>
                    <td className="py-2 text-[11px] text-gis-muted">
                      {formatUtcTimestamp(ds.download_timestamp)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
