import { Clock } from "lucide-react";
import { useState } from "react";
import { fetchExposure } from "../../api/analytics";
import { fetchIngestionDatasets } from "../../api/ingestion";
import { EmptyBlockedState } from "../../components/common/EmptyBlockedState";
import { LoadingSkeleton } from "../../components/common/LoadingSkeleton";
import { StatusBadge } from "../../components/common/StatusBadge";
import { useApiQuery } from "../../hooks/useApiQuery";
import { useDashboard } from "../../hooks/useDashboardContext";

export function TemporalAnalysisPage() {
  const { city, refreshTick } = useDashboard();
  const [startDate, setStartDate] = useState("2020-03-01");
  const [endDate, setEndDate] = useState("2020-03-31");
  const [compareYear, setCompareYear] = useState("2020");

  const query = useApiQuery(
    async (signal) => {
      const [datasets, exposure] = await Promise.all([
        fetchIngestionDatasets({ city }, signal),
        fetchExposure(city, signal),
      ]);
      return { datasets, exposure };
    },
    [city, refreshTick]
  );

  if (query.loading) return <LoadingSkeleton cards={3} />;
  if (query.error) {
    return (
      <EmptyBlockedState
        title="Unable to query temporal records"
        status="error"
        summary={query.error.message}
        onRetry={query.refetch}
      />
    );
  }

  const datasets = query.data?.datasets.datasets ?? [];
  const hasRealSeries = Boolean(query.data?.exposure.results_available);

  return (
    <div className="space-y-5">
      <div className="grid grid-cols-1 gap-3 rounded-xl border border-gis-border bg-gis-panel/90 p-4 md:grid-cols-4">
        <label className="text-xs text-gis-muted">
          Start Date
          <input
            aria-label="Temporal start date"
            type="date"
            value={startDate}
            onChange={(e) => setStartDate(e.target.value)}
            className="mt-1 w-full rounded-lg border border-gis-border bg-gis-surface px-2.5 py-1.5 text-xs text-gis-text"
          />
        </label>
        <label className="text-xs text-gis-muted">
          End Date
          <input
            aria-label="Temporal end date"
            type="date"
            value={endDate}
            onChange={(e) => setEndDate(e.target.value)}
            className="mt-1 w-full rounded-lg border border-gis-border bg-gis-surface px-2.5 py-1.5 text-xs text-gis-text"
          />
        </label>
        <label className="text-xs text-gis-muted">
          Reference Year
          <select
            aria-label="Select comparison year"
            value={compareYear}
            onChange={(e) => setCompareYear(e.target.value)}
            className="mt-1 w-full rounded-lg border border-gis-border bg-gis-surface px-2.5 py-1.5 text-xs text-gis-text"
          >
            <option value="2020">2020 (Configured Pilot)</option>
          </select>
        </label>
        <div className="flex items-end">
          <div className="flex items-center gap-2 rounded-lg border border-gis-border bg-gis-surface px-3 py-1.5 text-xs text-gis-muted">
            <Clock className="h-3.5 w-3.5 text-gis-accent" aria-hidden="true" />
            <span>{datasets.length} recorded dataset(s)</span>
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
        <div className="rounded-xl border border-gis-border bg-gis-panel/90 p-4">
          <div className="flex items-center justify-between">
            <h3 className="text-xs font-semibold text-gis-text">Landsat LST (30m)</h3>
            <StatusBadge status="unavailable" label="No series" />
          </div>
          <p className="mt-2 text-xs text-gis-muted">
            16-day revisit (8-day combined L8/L9). Maintained separately from MODIS 1 km.
          </p>
        </div>
        <div className="rounded-xl border border-gis-border bg-gis-panel/90 p-4">
          <div className="flex items-center justify-between">
            <h3 className="text-xs font-semibold text-gis-text">MODIS MOD11A2 (1000m)</h3>
            <StatusBadge status="unavailable" label="No series" />
          </div>
          <p className="mt-2 text-xs text-gis-muted">
            8-day clear-sky composite. Cloud-gap periods are never interpolated client-side.
          </p>
        </div>
        <div className="rounded-xl border border-gis-border bg-gis-panel/90 p-4">
          <div className="flex items-center justify-between">
            <h3 className="text-xs font-semibold text-gis-text">ERA5 2m Air Context (~27.8 km)</h3>
            <StatusBadge status="unavailable" label="Separate domain" />
          </div>
          <p className="mt-2 text-xs text-gis-muted">
            Atmospheric 2m air temperature is displayed separately from radiometric surface LST.
          </p>
        </div>
      </div>

      {!hasRealSeries && (
        <EmptyBlockedState
          title="Multi-temporal temperature records unavailable"
          status={query.data?.exposure.status ?? "blocked"}
          summary={`No real multi-date observations exist for ${startDate} to ${endDate}. Historical curves are withheld rather than invented or interpolated.`}
          blockers={query.data?.exposure.blockers ?? []}
          recommendations={query.data?.exposure.recommendations ?? []}
          onRetry={query.refetch}
        />
      )}
    </div>
  );
}
