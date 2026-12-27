import { MapPin } from "lucide-react";
import { Link } from "react-router-dom";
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
  const {
    city,
    refreshTick,
    health,
    analyticsStatus,
    coolingStatus,
    systemStatus,
    error: shellError,
    refreshAll,
  } = useDashboard();

  const ingestionQuery = useApiQuery(
    (signal) => fetchIngestionReport(city, signal),
    [city, refreshTick]
  );
  const exposureQuery = useApiQuery(
    (signal) => fetchExposure(city, signal),
    [city, refreshTick]
  );
  const inequalityQuery = useApiQuery(
    (signal) => fetchInequality(city, signal),
    [city, refreshTick]
  );
  const coolingQuery = useApiQuery(
    async (signal) => {
      const [summary, priority] = await Promise.all([
        fetchCoolingSummary(city, signal),
        fetchCoolingPriority({ city, limit: 100 }, signal),
      ]);
      return { summary, priority };
    },
    [city, refreshTick]
  );

  const refetchAllSections = () => {
    refreshAll();
    ingestionQuery.refetch();
    exposureQuery.refetch();
    inequalityQuery.refetch();
    coolingQuery.refetch();
  };

  if (
    shellError &&
    !ingestionQuery.data &&
    !exposureQuery.data &&
    !inequalityQuery.data &&
    !coolingQuery.data
  ) {
    return (
      <EmptyBlockedState
        title="Backend connection unavailable"
        status="error"
        summary={shellError.message}
        onRetry={refetchAllSections}
      />
    );
  }

  const allSectionsLoading =
    ingestionQuery.loading &&
    exposureQuery.loading &&
    inequalityQuery.loading &&
    coolingQuery.loading;

  if (allSectionsLoading) {
    return <LoadingSkeleton cards={6} />;
  }

  const expReport = exposureQuery.data?.results_available ? exposureQuery.data.report : null;
  const hiiReport = inequalityQuery.data?.results_available ? inequalityQuery.data.report : null;
  const cpsSummary = coolingQuery.data?.summary.results_available
    ? coolingQuery.data.summary.summary
    : null;
  const cpsZones = coolingQuery.data?.priority.results_available
    ? coolingQuery.data.priority.results
    : [];
  const validatedCount = ingestionQuery.data?.validation_status_counts.validated ?? null;
  const totalRecords = ingestionQuery.data?.total_records;

  const lstValue = exposureQuery.loading
    ? "Loading..."
    : exposureQuery.error
    ? "Request error"
    : formatMetric(expReport?.unweighted_mean_lst_c, 2, "°C");
  const popValue = exposureQuery.loading
    ? "Loading..."
    : exposureQuery.error
    ? "Request error"
    : formatInteger(expReport?.total_exposed_population);
  const hiiValue = inequalityQuery.loading
    ? "Loading..."
    : inequalityQuery.error
    ? "Request error"
    : formatMetric(hiiReport?.summary?.mean_hii_score, 3);
  const cpsValue = coolingQuery.loading
    ? "Loading..."
    : coolingQuery.error
    ? "Request error"
    : cpsSummary
    ? `${cpsSummary.eligible_zones_ranked} zones (max ${cpsSummary.max_cps.toFixed(1)})`
    : "Data unavailable";
  const validatedValue = ingestionQuery.loading
    ? "Loading..."
    : ingestionQuery.error
    ? "Request error"
    : validatedCount !== null && totalRecords !== undefined
    ? `${validatedCount} / ${totalRecords}`
    : "Data unavailable";
  const completenessValue = inequalityQuery.loading
    ? "Loading..."
    : hiiReport?.completeness.completeness_ratio !== undefined
    ? formatMetric(hiiReport.completeness.completeness_ratio * 100, 1, "%")
    : "Data unavailable";

  const hasAnyAnalytics = Boolean(expReport || hiiReport || cpsSummary);
  const sectionErrors = [
    ingestionQuery.error && `Ingestion: ${ingestionQuery.error.message}`,
    exposureQuery.error && `Exposure: ${exposureQuery.error.message}`,
    inequalityQuery.error && `Inequality: ${inequalityQuery.error.message}`,
    coolingQuery.error && `Cooling Priority: ${coolingQuery.error.message}`,
  ].filter((x): x is string => Boolean(x));

  const boundaryInfo = systemStatus?.boundary;

  return (
    <div className="space-y-6">
      {sectionErrors.length > 0 && (
        <EmptyBlockedState
          title="Some overview API sections failed or timed out"
          status="error"
          summary={sectionErrors.join(" | ")}
          onRetry={refetchAllSections}
        />
      )}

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
          value={validatedValue}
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

      {/* Independent Boundary & Ingestion Readiness Summary */}
      <section className="rounded-xl border border-gis-border bg-gis-panel/90 p-5 shadow-panel">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-start gap-3">
            <div className="rounded-lg border border-gis-accent/30 bg-gis-accent/10 p-2 text-gis-accent">
              <MapPin className="h-5 w-5" aria-hidden="true" />
            </div>
            <div>
              <h2 className="text-sm font-semibold text-gis-text">
                Bengaluru Spatial Boundary &amp; Dataset Availability
              </h2>
              <p className="mt-1 text-xs text-gis-muted">
                {boundaryInfo?.available
                  ? `${boundaryInfo.dataset_name ?? "Ward boundary"} active: ${boundaryInfo.feature_count} features (${boundaryInfo.crs ?? "EPSG:4326"}). Validated WorldPop & OpenStreetMap records: ${validatedCount ?? 0}.`
                  : `City boundary readiness pending or unavailable (${city}). Validated datasets: ${validatedCount ?? 0}.`}
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <StatusBadge
              status={boundaryInfo?.available ? "available" : "unavailable"}
              label={
                boundaryInfo?.available
                  ? `${boundaryInfo.feature_count} wards ready`
                  : "Boundary pending"
              }
            />
            <Link
              to="/heat-map"
              className="rounded-lg border border-gis-accent/50 bg-gis-accent/15 px-3 py-1.5 text-xs font-medium text-gis-accent hover:bg-gis-accent/25"
            >
              Open Interactive Map
            </Link>
          </div>
        </div>
      </section>

      {!hasAnyAnalytics && sectionErrors.length === 0 ? (
        <EmptyBlockedState
          title="Real data unavailable — Analytical charts withheld"
          status={analyticsStatus?.status ?? "blocked"}
          summary="Production thermal, exposure, HII, and CPS charts are withheld until satellite rasters (Landsat/MODIS) are acquired and Phases 4–6 complete. The validated Bengaluru ward boundary map and acquired WorldPop/OSM metadata remain accessible independently."
          blockers={coolingStatus?.blockers ?? analyticsStatus?.blockers ?? []}
          recommendations={
            coolingStatus?.recommendations ?? analyticsStatus?.recommendations ?? []
          }
          onRetry={refetchAllSections}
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
