import { fetchInequality } from "../../api/analytics";
import { KpiCard } from "../../components/cards/KpiCard";
import { PlotlyChart } from "../../components/charts/PlotlyChart";
import { EmptyBlockedState } from "../../components/common/EmptyBlockedState";
import { LoadingSkeleton } from "../../components/common/LoadingSkeleton";
import { StatusBadge } from "../../components/common/StatusBadge";
import { useApiQuery } from "../../hooks/useApiQuery";
import { useDashboard } from "../../hooks/useDashboardContext";
import { formatMetric } from "../../utils/formatters";

export function HeatInequalityPage() {
  const { city, refreshTick } = useDashboard();
  const query = useApiQuery((signal) => fetchInequality(city, signal), [city, refreshTick]);

  if (query.loading) return <LoadingSkeleton cards={4} />;
  if (query.error) {
    return (
      <EmptyBlockedState
        title="Unable to fetch Heat Inequality Index"
        status="error"
        summary={query.error.message}
        onRetry={query.refetch}
      />
    );
  }

  const resp = query.data;
  const report = resp?.results_available ? resp.report : null;
  const summary = report?.summary ?? null;

  return (
    <div className="space-y-5">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <KpiCard
          title="Mean HII Score"
          value={formatMetric(summary?.mean_hii_score, 3)}
          source="Phase 5 HII v1.0"
          tooltip="Mean Heat Inequality Index across complete zones (0–1 scale)."
          accent="warning"
        />
        <KpiCard
          title="Max HII Score"
          value={formatMetric(summary?.max_hii_score, 3)}
          source="Phase 5 HII v1.0"
          tooltip="Highest observed relative HII score among complete zones."
          accent="thermal"
        />
        <KpiCard
          title="Included Zones"
          value={
            report
              ? `${report.completeness.valid_zones} / ${report.completeness.total_zones}`
              : "Data unavailable"
          }
          source="Completeness Check"
          tooltip="Zones with valid LST, population, and NDVI values."
          accent="accent"
        />
        <KpiCard
          title="Excluded Incomplete Zones"
          value={report ? String(report.completeness.excluded_zones) : "Data unavailable"}
          source="Missing-Data Guard"
          tooltip="Zones excluded from normalization and scoring due to missing inputs."
          accent="default"
        />
      </div>

      {!report ? (
        <EmptyBlockedState
          title="Heat Inequality Index results unavailable"
          status={resp?.status ?? "blocked"}
          summary="HII scores are computed strictly by the backend when validated datasets and boundaries exist. No client-side recalculation or mock scores are used."
          blockers={resp?.blockers ?? []}
          recommendations={resp?.recommendations ?? []}
          onRetry={query.refetch}
        />
      ) : (
        <div className="space-y-4">
          {summary && (
            <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
              <PlotlyChart
                title="HII Tier Distribution"
                data={[
                  {
                    type: "bar",
                    x: Object.keys(summary.tier_counts),
                    y: Object.values(summary.tier_counts),
                    marker: { color: "#38bdf8" },
                  },
                ]}
              />
              <PlotlyChart
                title="Zone-wise HII v1.0 Comparison"
                data={[
                  {
                    type: "bar",
                    x: report.zones.filter((z) => z.hii_score !== null).map((z) => z.zone_id),
                    y: report.zones
                      .filter((z) => z.hii_score !== null)
                      .map((z) => z.hii_score as number),
                    marker: { color: "#f97316" },
                  },
                ]}
              />
            </div>
          )}

          <section className="rounded-xl border border-gis-border bg-gis-panel/90 p-5 shadow-panel">
            <h3 className="text-sm font-semibold text-gis-text">
              Methodology &amp; Configured Component Weights
            </h3>
            <p className="mt-1 font-mono text-xs text-gis-accent">
              {report.methodology.formula ?? report.methodology.name}
            </p>
            <div className="mt-3 flex flex-wrap gap-2">
              {Object.entries(
                report.methodology.effective_weights ?? report.methodology.configured_weights
              ).map(([k, w]) => (
                <StatusBadge key={k} status="ok" label={`${k}: ${(w * 100).toFixed(0)}%`} />
              ))}
            </div>
            <ul className="mt-3 list-disc space-y-1 pl-5 text-xs text-gis-muted">
              {report.methodology.limitations.map((lim, idx) => (
                <li key={idx}>{lim}</li>
              ))}
            </ul>
          </section>

          {report.excluded_zones_detail.length > 0 && (
            <section className="rounded-xl border border-gis-border bg-gis-panel/90 p-5 shadow-panel">
              <h3 className="text-sm font-semibold text-gis-text">
                Excluded Incomplete Zones ({report.excluded_zones_detail.length})
              </h3>
              <ul className="mt-2 space-y-1.5 text-xs text-gis-muted">
                {report.excluded_zones_detail.map((item) => (
                  <li
                    key={item.zone_id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-gis-border bg-gis-surface/70 px-3 py-2"
                  >
                    <span className="font-mono text-gis-text">{item.zone_id}</span>
                    <span>{item.exclusion_reasons.join(", ")}</span>
                  </li>
                ))}
              </ul>
            </section>
          )}
        </div>
      )}

      <section className="rounded-xl border border-gis-border bg-gis-panel/90 p-4 text-xs text-gis-muted">
        <strong className="text-gis-text">Methodological Notice:</strong> HII v1.0 is a
        project-defined composite indicator, not an official government or medical risk score.
        Normalization and weights shape relative values, and zones with missing data are
        excluded rather than imputed.
      </section>
    </div>
  );
}
