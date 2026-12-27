import { Trees } from "lucide-react";
import { fetchInequality } from "../../api/analytics";
import { KpiCard } from "../../components/cards/KpiCard";
import { PlotlyChart } from "../../components/charts/PlotlyChart";
import { EmptyBlockedState } from "../../components/common/EmptyBlockedState";
import { LoadingSkeleton } from "../../components/common/LoadingSkeleton";
import { useApiQuery } from "../../hooks/useApiQuery";
import { useDashboard } from "../../hooks/useDashboardContext";
import { formatMetric } from "../../utils/formatters";

export function VegetationPage() {
  const { city, refreshTick } = useDashboard();
  const query = useApiQuery((signal) => fetchInequality(city, signal), [city, refreshTick]);

  if (query.loading) return <LoadingSkeleton cards={3} />;
  if (query.error) {
    return (
      <EmptyBlockedState
        title="Unable to query vegetation analytics"
        status="error"
        summary={query.error.message}
        onRetry={query.refetch}
      />
    );
  }

  const data = query.data;
  const validZones =
    data?.results_available && data.report
      ? data.report.zones.filter((z) => z.ndvi_mean !== undefined && z.ndvi_mean !== null)
      : [];

  const meanNdvi =
    validZones.length > 0
      ? validZones.reduce((acc, z) => acc + (z.ndvi_mean ?? 0), 0) / validZones.length
      : null;

  return (
    <div className="space-y-5">
      <div className="rounded-xl border border-gis-border bg-gis-panel/90 p-5 shadow-panel">
        <div className="flex items-start gap-3">
          <div className="rounded-lg border border-gis-vegetation/30 bg-gis-vegetation/10 p-2 text-gis-vegetation">
            <Trees className="h-5 w-5" aria-hidden="true" />
          </div>
          <div>
            <h2 className="text-sm font-semibold text-gis-text">
              NDVI &amp; Urban Vegetation Methodology
            </h2>
            <p className="mt-1 font-mono text-xs text-gis-vegetation">
              NDVI = (NIR - Red) / (NIR + Red)
            </p>
            <p className="mt-1 text-xs text-gis-muted">
              NDVI is computed exclusively from calibrated Red and Near-Infrared surface
              reflectance bands (bounded to [-1.0, 1.0]) and is never derived from thermal
              temperature data.
            </p>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        <KpiCard
          title="Mean Zone NDVI"
          value={formatMetric(meanNdvi, 3)}
          source="Landsat Collection 2 SR"
          tooltip="Average Normalized Difference Vegetation Index across validated zones."
          accent="vegetation"
        />
        <KpiCard
          title="Valid NDVI Zones"
          value={validZones.length > 0 ? String(validZones.length) : "Data unavailable"}
          source="Phase 4/5 Zonal Stats"
          tooltip="Zones with valid surface-reflectance NDVI values."
          accent="accent"
        />
        <KpiCard
          title="Vegetation Legend"
          value="[-1.0, +1.0]"
          source="Surface Reflectance"
          tooltip="<0: Water/Built; 0.0–0.2: Sparse/Bare; 0.2–0.5: Moderate; >0.5: Dense Vegetation."
          accent="vegetation"
        />
      </div>

      {!data?.results_available || validZones.length === 0 ? (
        <EmptyBlockedState
          title="NDVI & vegetation observations unavailable"
          status={data?.status ?? "unavailable"}
          summary="No calibrated surface-reflectance NDVI zones have been produced yet."
          blockers={data?.blockers ?? []}
          recommendations={data?.recommendations ?? []}
          onRetry={query.refetch}
        />
      ) : (
        <PlotlyChart
          title="Zone-wise Mean NDVI"
          data={[
            {
              type: "bar",
              x: validZones.map((z) => z.zone_id),
              y: validZones.map((z) => z.ndvi_mean ?? 0),
              marker: { color: "#22c55e" },
            },
          ]}
          layout={{
            xaxis: { title: { text: "Zone ID" }, gridcolor: "#24324d" },
            yaxis: { title: { text: "Mean NDVI" }, range: [-1, 1], gridcolor: "#24324d" },
          }}
        />
      )}
    </div>
  );
}
