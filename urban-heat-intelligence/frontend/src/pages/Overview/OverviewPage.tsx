import { fetchExposure, fetchInequality } from "../../api/analytics";
import { fetchCoolingPriority, fetchCoolingSummary } from "../../api/cooling";
import { fetchIngestionReport } from "../../api/ingestion";
import { KpiCard } from "../../components/cards/KpiCard";
import { PlotlyChart } from "../../components/charts/PlotlyChart";
import { EmptyBlockedState } from "../../components/common/EmptyBlockedState";
import { LoadingSkeleton } from "../../components/common/LoadingSkeleton";
import { StatusBadge } from "../../components/common/StatusBadge";
import { useApiQuery } from "../../hooks/useApiQuery";
import { useDashboard } from "../../hooks/useDashboardContext";
import { formatInteger, formatMetric } from "../../utils/formatters";

export function OverviewPage() {
  const { city, health, analyticsStatus, coolingStatus, error: shellError } = useDashboard();

  const overviewQuery = useApiQuery(
    async (signal) => {
      const [ingestionReport, exposure, inequality, coolingSummary, coolingPriority] =
        await Promise.all([
          fetchIngestionReport(city, signal),
          fetchExposure(city, signal),
          fetchInequality(city, signal),
          fetchCoolingSummary(city, signal),
          fetchCoolingPriority({ city, limit: 100 }, signal),
        ]);
      return { ingestionReport, exposure, inequality, coolingSummary, coolingPriority };
    },
    [city]
  );

  if (shellError) {
    return (
      <EmptyBlockedState
        title="Backend connection unavailable"
        status="error"
        summary={shellError.message}
        onRetry={overviewQuery.refetch}
      />
    );
  }

  if (overviewQuery.loading) {
    return <LoadingSkeleton cards={6} />;
  }

  if (overviewQuery.error) {
    return (
      <EmptyBlockedState
        title="Failed to load overview metrics"
        status="error"
        summary={overviewQuery.error.message}
        onRetry={overviewQuery.refetch}
      />
    );
  }

  const data = overviewQuery.data;
  const expReport = data?.exposure.results_available ? data.exposure.report : null;
  const hiiReport = data?.inequality.results_available ? data.inequality.report : null;
  const cpsSummary = data?.coolingSummary.results_available ? data.coolingSummary.summary : null;
  const cpsZones = data?.coolingPriority.results_available ? data.coolingPriority.results : [];
  const validatedCount = data?.ingestionReport.validation_status_counts.validated ?? null;

  const lstValue = formatMetric(expReport?.unweighted_mean_lst_c, 2, "°C");
  const popValue = formatInteger(expReport?.total_exposed_population);
  const hiiValue = formatMetric(hiiReport?.summary?.mean_hii_score, 3);
  const cpsValue = cpsSummary
    ? `${cpsSummary.eligible_zones_ranked} zones (max ${cpsSummary.max_cps.toFixed(1)})`
    : "Data unavailable";
  const completenessValue =
    hiiReport?.completeness.completeness_ratio !== undefined
      ? formatMetric(hiiReport.completeness.completeness_ratio * 100, 1, "%")
      : "Data unavailable";

  const hasAnyAnalytics = Boolean(expReport || hiiReport || cpsSummary);

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
        <KpiCard
          title="Average Satellite LST"
          value={lstValue}
          source={expReport ? expReport.lst_sensor : "Landsat / MODIS"}
          tooltip="Mean Land Surface Temperature across valid spatial zones. Never substitutes 0 for missing data."
          accent="thermal"
        />
        <KpiCard
          title="Population Exposure"
          value={popValue}
          unit={expReport ? "people" : undefined}
          source="WorldPop 100m Grid"
          tooltip="Total WorldPop population summed across zones with both valid LST and valid population."
          accent="accent"
        />
        <KpiCard
          title="Mean Heat Inequality (HII)"
          value={hiiValue}
          unit={hiiReport?.summary ? "0–1 index" : undefined}
          source="Phase 5 HII v1.0"
          tooltip="Project-defined composite index combining normalized LST, population density, vegetation deficit, and built-up ratio."
          accent="warning"
        />
        <KpiCard
          title="Cooling Priority Zones"
          value={cpsValue}
          source="Phase 6 CPS v1.0"
          tooltip="Count of eligible complete spatial zones ranked on the 0–100 Cooling Priority Score scale."
          accent="thermal"
        />
        <KpiCard
          title="Validated Datasets"
          value={
            validatedCount !== null && data?.ingestionReport.total_records !== undefined
              ? `${validatedCount} / ${data.ingestionReport.total_records}`
              : "Data unavailable"
          }
          source="Phase 2 Metadata Store"
          tooltip="Datasets confirmed as downloaded and validated with matching SHA-256 checksums."
          accent="vegetation"
        />
        <KpiCard
          title="Data Completeness"
          value={completenessValue}
          source="Phase 5/6 Quality Gate"
          tooltip="Percentage of study zones containing all required valid indicators without zero-imputation."
          accent="accent"
        />
      </div>

      {!hasAnyAnalytics ? (
        <EmptyBlockedState
          title="Real data unavailable — Analytical charts withheld"
          status={analyticsStatus?.status ?? "blocked"}
          summary="Production analytics are blocked until verified city boundaries and validated Phase 2 datasets are processed. Empty states are shown instead of fabricated visualizations."
          blockers={coolingStatus?.blockers ?? analyticsStatus?.blockers ?? []}
          recommendations={
            coolingStatus?.recommendations ?? analyticsStatus?.recommendations ?? []
          }
          onRetry={overviewQuery.refetch}
        />
      ) : (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          {expReport && expReport.temperature_bands.length > 0 && (
            <PlotlyChart
              title="Population Exposure Across Temperature Bands"
              data={[
                {
                  type: "bar",
                  x: expReport.temperature_bands.map((b) => b.band),
                  y: expReport.temperature_bands.map((b) => b.population_sum),
                  marker: { color: "#f97316" },
                },
              ]}
              layout={{
                xaxis: { title: { text: "LST Band" }, gridcolor: "#24324d" },
                yaxis: { title: { text: "Population" }, gridcolor: "#24324d" },
              }}
            />
          )}

          {hiiReport && hiiReport.zones.some((z) => z.hii_score !== null) && (
            <PlotlyChart
              title="Heat Inequality Index (HII) Distribution"
              data={[
                {
                  type: "histogram",
                  x: hiiReport.zones
                    .map((z) => z.hii_score)
                    .filter((v): v is number => v !== null),
                  marker: { color: "#38bdf8" },
                },
              ]}
              layout={{
                xaxis: { title: { text: "HII v1.0 Score (0–1)" }, gridcolor: "#24324d" },
                yaxis: { title: { text: "Zone Count" }, gridcolor: "#24324d" },
              }}
            />
          )}

          {cpsSummary && (
            <PlotlyChart
              title="Cooling Priority Category Distribution"
              data={[
                {
                  type: "bar",
                  x: Object.keys(cpsSummary.category_counts),
                  y: Object.values(cpsSummary.category_counts),
                  marker: { color: "#22c55e" },
                },
              ]}
              layout={{
                xaxis: { title: { text: "Priority Category" }, gridcolor: "#24324d" },
                yaxis: { title: { text: "Zones" }, gridcolor: "#24324d" },
              }}
            />
          )}

          {cpsZones.length > 0 && (
            <PlotlyChart
              title="Zone LST vs. Cooling Priority Score"
              data={[
                {
                  type: "scatter",
                  mode: "markers",
                  x: cpsZones.map((z) => z.lst_c ?? null),
                  y: cpsZones.map((z) => z.cooling_priority_score ?? null),
                  text: cpsZones.map((z) => z.zone_id),
                  marker: { color: "#eab308", size: 8 },
                },
              ]}
              layout={{
                xaxis: { title: { text: "Satellite LST (°C)" }, gridcolor: "#24324d" },
                yaxis: { title: { text: "CPS (0–100)" }, gridcolor: "#24324d" },
              }}
            />
          )}
        </div>
      )}

      <section className="rounded-xl border border-gis-border bg-gis-panel/90 p-5 shadow-panel">
        <h2 className="text-sm font-semibold text-gis-text">System &amp; Gate Summary</h2>
        <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <div className="rounded-lg border border-gis-border bg-gis-surface/80 p-3">
            <p className="text-xs text-gis-muted">FastAPI Backend</p>
            <div className="mt-1.5 flex items-center justify-between">
              <span className="font-mono text-xs text-gis-text">
                {health?.python_version ? `Python ${health.python_version}` : "Unknown"}
              </span>
              <StatusBadge status={health?.status ?? "unavailable"} />
            </div>
          </div>

          <div className="rounded-lg border border-gis-border bg-gis-surface/80 p-3">
            <p className="text-xs text-gis-muted">Phase 4/5 Activation Gate</p>
            <div className="mt-1.5 flex items-center justify-between">
              <span className="font-mono text-xs text-gis-text">{city}</span>
              <StatusBadge status={analyticsStatus?.status ?? "blocked"} />
            </div>
          </div>

          <div className="rounded-lg border border-gis-border bg-gis-surface/80 p-3">
            <p className="text-xs text-gis-muted">Phase 6 Cooling Priority</p>
            <div className="mt-1.5 flex items-center justify-between">
              <span className="font-mono text-xs text-gis-text">
                {coolingStatus?.priority_available ? "Persisted" : "No output"}
              </span>
              <StatusBadge status={coolingStatus?.status ?? "blocked"} />
            </div>
          </div>

          <div className="rounded-lg border border-gis-border bg-gis-surface/80 p-3">
            <p className="text-xs text-gis-muted">Ingestion Validated</p>
            <div className="mt-1.5 flex items-center justify-between">
              <span className="font-mono text-xs text-gis-text">
                {validatedCount ?? 0} validated
              </span>
              <StatusBadge
                status={validatedCount && validatedCount > 0 ? "validated" : "unavailable"}
              />
            </div>
          </div>
        </div>
      </section>
    </div>
  );
}
