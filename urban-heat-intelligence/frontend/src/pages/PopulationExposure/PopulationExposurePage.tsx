import { fetchExposure } from "../../api/analytics";
import { KpiCard } from "../../components/cards/KpiCard";
import { PlotlyChart } from "../../components/charts/PlotlyChart";
import { EmptyBlockedState } from "../../components/common/EmptyBlockedState";
import { LoadingSkeleton } from "../../components/common/LoadingSkeleton";
import { useApiQuery } from "../../hooks/useApiQuery";
import { useDashboard } from "../../hooks/useDashboardContext";
import { formatInteger, formatMetric } from "../../utils/formatters";

export function PopulationExposurePage() {
  const { city, refreshTick } = useDashboard();
  const query = useApiQuery((signal) => fetchExposure(city, signal), [city, refreshTick]);

  if (query.loading) return <LoadingSkeleton cards={4} />;
  if (query.error) {
    return (
      <EmptyBlockedState
        title="Unable to fetch population exposure"
        status="error"
        summary={query.error.message}
        onRetry={query.refetch}
      />
    );
  }

  const resp = query.data;
  const report = resp?.results_available ? resp.report : null;

  return (
    <div className="space-y-5">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <KpiCard
          title="Valid Exposed Population"
          value={formatInteger(report?.total_exposed_population)}
          unit={report ? "people" : undefined}
          source="WorldPop 100m"
          tooltip="Sum of WorldPop population across zones with both valid LST and valid population."
          accent="accent"
        />
        <KpiCard
          title="Population-Weighted LST"
          value={formatMetric(report?.population_weighted_lst_c, 2, "°C")}
          source={report?.lst_sensor ?? "Satellite LST"}
          tooltip="Sum(pop_i * LST_i) / Sum(pop_i); weights temperatures by resident counts."
          accent="thermal"
        />
        <KpiCard
          title="Unweighted Mean LST"
          value={formatMetric(report?.unweighted_mean_lst_c, 2, "°C")}
          source={report?.lst_sensor ?? "Satellite LST"}
          tooltip="Arithmetic mean LST across eligible zones."
          accent="default"
        />
        <KpiCard
          title="Exposure Delta"
          value={formatMetric(report?.exposure_delta_c, 2, "°C")}
          source="Weighted - Unweighted"
          tooltip="Positive delta indicates populations are concentrated in hotter-than-average zones."
          accent="warning"
        />
      </div>

      {!report ? (
        <EmptyBlockedState
          title="Population heat exposure data unavailable"
          status={resp?.status ?? "blocked"}
          summary="Missing population values are never substituted with zero. Exposure calculations require validated WorldPop and satellite LST datasets."
          blockers={resp?.blockers ?? []}
          recommendations={resp?.recommendations ?? []}
          onRetry={query.refetch}
        />
      ) : (
        <>
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <PlotlyChart
              title="Population Distribution Across Temperature Bands"
              data={[
                {
                  type: "bar",
                  x: report.temperature_bands.map((b) => b.band),
                  y: report.temperature_bands.map((b) => b.population_sum),
                  marker: { color: "#f97316" },
                },
              ]}
              layout={{
                xaxis: { title: { text: "Temperature Band" }, gridcolor: "#24324d" },
                yaxis: { title: { text: "Population" }, gridcolor: "#24324d" },
              }}
            />

            <div className="rounded-xl border border-gis-border bg-gis-panel/90 p-5 shadow-panel">
              <h3 className="text-sm font-semibold text-gis-text">Completeness &amp; Exclusions</h3>
              <dl className="mt-3 grid grid-cols-2 gap-3 text-xs">
                <div className="rounded-lg border border-gis-border bg-gis-surface/80 p-3">
                  <dt className="text-gis-muted">Valid Zones</dt>
                  <dd className="mt-1 font-mono text-base text-gis-text">
                    {report.completeness.valid_zones} / {report.completeness.total_zones}
                  </dd>
                </div>
                <div className="rounded-lg border border-gis-border bg-gis-surface/80 p-3">
                  <dt className="text-gis-muted">Excluded Zones</dt>
                  <dd className="mt-1 font-mono text-base text-amber-300">
                    {report.completeness.excluded_zones}
                  </dd>
                </div>
              </dl>
              <p className="mt-3 text-xs text-gis-muted">
                Completeness: {(report.completeness.completeness_ratio * 100).toFixed(1)}%
              </p>
            </div>
          </div>
        </>
      )}

      <section className="rounded-xl border border-gis-border bg-gis-panel/90 p-5 text-xs text-gis-muted shadow-panel">
        <h3 className="text-sm font-semibold text-gis-text">Metric Distinctions</h3>
        <ul className="mt-2 list-disc space-y-1 pl-5">
          <li>
            <strong className="text-gis-text">Population:</strong> Total WorldPop resident count
            within a spatial unit.
          </li>
          <li>
            <strong className="text-gis-text">Population Density:</strong> Residents per square
            kilometer (used in composite HII normalization).
          </li>
          <li>
            <strong className="text-gis-text">Population-Weighted Temperature Exposure:</strong>{" "}
            Average surface temperature experienced per resident across valid zones.
          </li>
        </ul>
      </section>
    </div>
  );
}
