import { useState } from "react";
import {
  fetchCoolingPriority,
  fetchCoolingRecommendations,
  fetchCoolingSummary,
  fetchCoolingZoneDetail,
} from "../../api/cooling";
import { KpiCard } from "../../components/cards/KpiCard";
import { EmptyBlockedState } from "../../components/common/EmptyBlockedState";
import { LoadingSkeleton } from "../../components/common/LoadingSkeleton";
import { StatusBadge } from "../../components/common/StatusBadge";
import { useApiQuery } from "../../hooks/useApiQuery";
import { useDashboard } from "../../hooks/useDashboardContext";
import type { CoolingZoneDetailResponse } from "../../types/api";
import { formatInteger, formatMetric } from "../../utils/formatters";

const CATEGORIES = [
  "",
  "Very High Priority",
  "High Priority",
  "Medium Priority",
  "Low Priority",
];

const INTERVENTION_TYPES = [
  "",
  "urban_tree_plantation",
  "green_corridor_development",
  "park_and_green_space_improvement",
  "cool_roof_programmes",
  "urban_shade_infrastructure",
  "permeable_surface_improvement",
  "vegetation_restoration_and_protection",
];

export function CoolingPriorityPage() {
  const { city, refreshTick } = useDashboard();
  const [category, setCategory] = useState("");
  const [zoneSearch, setZoneSearch] = useState("");
  const [interventionType, setInterventionType] = useState("");
  const [offset, setOffset] = useState(0);
  const [sortAsc, setSortAsc] = useState(true);
  const [selectedZoneDetail, setSelectedZoneDetail] =
    useState<CoolingZoneDetailResponse | null>(null);
  const [zoneDetailError, setZoneDetailError] = useState<string | null>(null);
  const limit = 25;

  const query = useApiQuery(
    async (signal) => {
      const [summary, priority, recs] = await Promise.all([
        fetchCoolingSummary(city, signal),
        fetchCoolingPriority(
          {
            city,
            category: category || undefined,
            zone_id: zoneSearch.trim() || undefined,
            limit,
            offset,
          },
          signal
        ),
        fetchCoolingRecommendations(
          {
            city,
            zone_id: zoneSearch.trim() || undefined,
            intervention_type: interventionType || undefined,
            limit: 50,
          },
          signal
        ),
      ]);
      return { summary, priority, recs };
    },
    [city, refreshTick, category, offset, zoneSearch, interventionType]
  );

  const handleInspectZone = async (zoneId: string) => {
    setZoneDetailError(null);
    try {
      const detail = await fetchCoolingZoneDetail(zoneId, city);
      setSelectedZoneDetail(detail);
    } catch (err) {
      setZoneDetailError(err instanceof Error ? err.message : "Failed to load zone details.");
    }
  };

  if (query.loading) return <LoadingSkeleton cards={4} />;
  if (query.error) {
    return (
      <EmptyBlockedState
        title="Unable to fetch Cooling Priority data"
        status="error"
        summary={query.error.message}
        onRetry={query.refetch}
      />
    );
  }

  const summaryResp = query.data?.summary;
  const priorityResp = query.data?.priority;
  const recsResp = query.data?.recs;
  const counts = summaryResp?.summary?.category_counts ?? {};

  const filteredZones = [...(priorityResp?.results ?? [])]
    .filter((z) =>
      zoneSearch.trim()
        ? z.zone_id.toLowerCase().includes(zoneSearch.trim().toLowerCase())
        : true
    )
    .sort((a, b) => {
      const ra = a.priority_rank ?? Number.MAX_SAFE_INTEGER;
      const rb = b.priority_rank ?? Number.MAX_SAFE_INTEGER;
      return sortAsc ? ra - rb : rb - ra;
    });

  return (
    <div className="space-y-5">
      <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 p-4 text-xs text-amber-200">
        <strong>Planning Disclaimer:</strong> Cooling priority classifications are
        project-defined analytical planning aids and are not official government
        intervention decisions.
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <KpiCard
          title="Very High Priority"
          value={
            summaryResp?.results_available
              ? String(counts["Very High Priority"] ?? 0)
              : "Data unavailable"
          }
          source="CPS >= 80"
          tooltip="Eligible complete zones scoring >= 80 on the 0–100 CPS v1.0 scale."
          accent="thermal"
        />
        <KpiCard
          title="High Priority"
          value={
            summaryResp?.results_available
              ? String(counts["High Priority"] ?? 0)
              : "Data unavailable"
          }
          source="CPS 60–79.99"
          tooltip="Eligible complete zones scoring between 60 and 79.99."
          accent="warning"
        />
        <KpiCard
          title="Medium Priority"
          value={
            summaryResp?.results_available
              ? String(counts["Medium Priority"] ?? 0)
              : "Data unavailable"
          }
          source="CPS 40–59.99"
          tooltip="Eligible complete zones scoring between 40 and 59.99."
          accent="accent"
        />
        <KpiCard
          title="Low Priority"
          value={
            summaryResp?.results_available
              ? String(counts["Low Priority"] ?? 0)
              : "Data unavailable"
          }
          source="CPS < 40"
          tooltip="Eligible complete zones scoring below 40."
          accent="vegetation"
        />
      </div>

      {/* Filters */}
      <div className="grid grid-cols-1 gap-3 rounded-xl border border-gis-border bg-gis-panel/90 p-4 md:grid-cols-4">
        <label className="text-xs text-gis-muted">
          Priority Category
          <select
            aria-label="Filter by priority category"
            value={category}
            onChange={(e) => {
              setCategory(e.target.value);
              setOffset(0);
            }}
            className="mt-1 w-full rounded-lg border border-gis-border bg-gis-surface px-2.5 py-1.5 text-xs text-gis-text"
          >
            <option value="">All Categories</option>
            {CATEGORIES.filter(Boolean).map((cat) => (
              <option key={cat} value={cat}>
                {cat}
              </option>
            ))}
          </select>
        </label>

        <label className="text-xs text-gis-muted">
          Zone Identifier
          <input
            aria-label="Filter by zone identifier"
            type="text"
            value={zoneSearch}
            onChange={(e) => setZoneSearch(e.target.value)}
            placeholder="e.g. cell_00001"
            className="mt-1 w-full rounded-lg border border-gis-border bg-gis-surface px-2.5 py-1.5 text-xs text-gis-text placeholder:text-gis-subtle"
          />
        </label>

        <label className="text-xs text-gis-muted">
          Intervention Type
          <select
            aria-label="Filter by intervention type"
            value={interventionType}
            onChange={(e) => setInterventionType(e.target.value)}
            className="mt-1 w-full rounded-lg border border-gis-border bg-gis-surface px-2.5 py-1.5 text-xs text-gis-text"
          >
            <option value="">All Interventions</option>
            {INTERVENTION_TYPES.filter(Boolean).map((t) => (
              <option key={t} value={t}>
                {t}
              </option>
            ))}
          </select>
        </label>

        <div className="flex items-end gap-2">
          <button
            type="button"
            onClick={() => setSortAsc((s) => !s)}
            className="w-full rounded-lg border border-gis-border bg-gis-elevated px-3 py-1.5 text-xs font-medium text-gis-text hover:border-gis-accent"
          >
            Sort Rank: {sortAsc ? "1 → N" : "N → 1"}
          </button>
        </div>
      </div>

      {!priorityResp?.results_available ? (
        <EmptyBlockedState
          title="Cooling Priority rankings unavailable"
          status={priorityResp?.status ?? "blocked"}
          summary="No synthetic Bengaluru rankings are generated. Verified boundaries, validated datasets, and Phase 5 outputs must exist first."
          blockers={priorityResp?.blockers ?? []}
          recommendations={priorityResp?.recommendations ?? []}
          onRetry={query.refetch}
        />
      ) : (
        <div className="space-y-5">
          <div className="overflow-x-auto rounded-xl border border-gis-border bg-gis-panel/90 shadow-panel">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-gis-border bg-gis-surface text-gis-muted">
                <tr>
                  <th className="px-4 py-3">Rank</th>
                  <th className="px-4 py-3">Zone ID</th>
                  <th className="px-4 py-3">CPS (0–100)</th>
                  <th className="px-4 py-3">Category</th>
                  <th className="px-4 py-3">LST (°C)</th>
                  <th className="px-4 py-3">Population</th>
                  <th className="px-4 py-3">HII</th>
                  <th className="px-4 py-3">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gis-border">
                {filteredZones.map((zone) => (
                  <tr key={zone.zone_id} className="hover:bg-gis-elevated/50">
                    <td className="px-4 py-2.5 font-mono">
                      {zone.priority_rank ?? "Excluded"}
                    </td>
                    <td className="px-4 py-2.5 font-mono text-gis-accent">{zone.zone_id}</td>
                    <td className="px-4 py-2.5 font-mono">
                      {formatMetric(zone.cooling_priority_score, 2)}
                    </td>
                    <td className="px-4 py-2.5">
                      <StatusBadge
                        status={
                          zone.priority_category === "Very High Priority"
                            ? "failed"
                            : zone.priority_category === "High Priority"
                            ? "warning"
                            : "ok"
                        }
                        label={zone.priority_category ?? "insufficient_data"}
                      />
                    </td>
                    <td className="px-4 py-2.5 font-mono">{formatMetric(zone.lst_c, 2)}</td>
                    <td className="px-4 py-2.5 font-mono">
                      {formatInteger(zone.population_sum)}
                    </td>
                    <td className="px-4 py-2.5 font-mono">
                      {formatMetric(zone.hii_score, 3)}
                    </td>
                    <td className="px-4 py-2.5">
                      <button
                        type="button"
                        onClick={() => handleInspectZone(zone.zone_id)}
                        className="rounded border border-gis-border px-2 py-1 text-[11px] text-gis-text hover:border-gis-accent hover:text-gis-accent"
                      >
                        Inspect
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>

            <div className="flex items-center justify-between border-t border-gis-border px-4 py-2.5 text-xs text-gis-muted">
              <span>
                Showing {filteredZones.length} of {priorityResp.total_matching ?? filteredZones.length}
              </span>
              <div className="flex gap-2">
                <button
                  type="button"
                  disabled={offset === 0}
                  onClick={() => setOffset((o) => Math.max(0, o - limit))}
                  className="rounded border border-gis-border px-2.5 py-1 disabled:opacity-40"
                >
                  Previous
                </button>
                <button
                  type="button"
                  disabled={offset + limit >= (priorityResp.total_matching ?? 0)}
                  onClick={() => setOffset((o) => o + limit)}
                  className="rounded border border-gis-border px-2.5 py-1 disabled:opacity-40"
                >
                  Next
                </button>
              </div>
            </div>
          </div>

          {zoneDetailError && (
            <p className="text-xs text-rose-300">{zoneDetailError}</p>
          )}

          {selectedZoneDetail?.zone && (
            <section className="rounded-xl border border-gis-accent/40 bg-gis-panel p-5 shadow-panel">
              <h3 className="text-sm font-semibold text-gis-text">
                Zone Detail: {selectedZoneDetail.zone_id}
              </h3>
              <dl className="mt-3 grid grid-cols-2 gap-3 text-xs sm:grid-cols-4">
                <div>
                  <dt className="text-gis-muted">CPS Score</dt>
                  <dd className="font-mono text-gis-text">
                    {formatMetric(selectedZoneDetail.zone.cooling_priority_score, 2)}
                  </dd>
                </div>
                <div>
                  <dt className="text-gis-muted">Rank / Category</dt>
                  <dd className="text-gis-text">
                    #{selectedZoneDetail.zone.priority_rank ?? "N/A"} ·{" "}
                    {selectedZoneDetail.zone.priority_category ?? "insufficient_data"}
                  </dd>
                </div>
                <div>
                  <dt className="text-gis-muted">HII / LST</dt>
                  <dd className="font-mono text-gis-text">
                    {formatMetric(selectedZoneDetail.zone.hii_score, 3)} /{" "}
                    {formatMetric(selectedZoneDetail.zone.lst_c, 2, "°C")}
                  </dd>
                </div>
                <div>
                  <dt className="text-gis-muted">NDVI / Built-up</dt>
                  <dd className="font-mono text-gis-text">
                    {formatMetric(selectedZoneDetail.zone.ndvi_mean, 3)} /{" "}
                    {formatMetric(selectedZoneDetail.zone.built_up_ratio, 3)}
                  </dd>
                </div>
              </dl>
              {selectedZoneDetail.zone.exclusion_reasons.length > 0 && (
                <p className="mt-2 text-xs text-amber-300">
                  Exclusions: {selectedZoneDetail.zone.exclusion_reasons.join(", ")}
                </p>
              )}
            </section>
          )}

          {recsResp?.results_available && (
            <section className="rounded-xl border border-gis-border bg-gis-panel/90 p-5 shadow-panel">
              <h3 className="text-sm font-semibold text-gis-text">
                Preliminary Cooling Intervention Suggestions ({recsResp.results.length})
              </h3>
              <p className="mt-1 text-xs text-gis-muted">{recsResp.methodology_note}</p>
              <div className="mt-3 space-y-2.5">
                {recsResp.results.map((rec, idx) => (
                  <div
                    key={`${rec.zone_id}-${rec.intervention_type}-${idx}`}
                    className="rounded-lg border border-gis-border bg-gis-surface/80 p-3 text-xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-semibold text-gis-text">
                        {rec.intervention_label} ({rec.zone_id}, Rank #{rec.priority_rank})
                      </span>
                      <StatusBadge status="warning" label="Preliminary Suggestion" />
                    </div>
                    <p className="mt-1 text-gis-muted">{rec.justification}</p>
                    <p className="mt-1 text-[11px] text-gis-subtle">{rec.limitations}</p>
                  </div>
                ))}
              </div>
            </section>
          )}
        </div>
      )}
    </div>
  );
}
