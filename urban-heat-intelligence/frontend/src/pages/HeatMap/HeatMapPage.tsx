import L from "leaflet";
import { Compass, Info, Layers, Map as MapIcon, Maximize2, Minimize2 } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { GeoJSON, MapContainer, TileLayer, useMap } from "react-leaflet";
import { fetchCityBoundary } from "../../api/geo";
import { EmptyBlockedState } from "../../components/common/EmptyBlockedState";
import { LoadingSkeleton } from "../../components/common/LoadingSkeleton";
import { StatusBadge } from "../../components/common/StatusBadge";
import { useApiQuery } from "../../hooks/useApiQuery";
import { useDashboard } from "../../hooks/useDashboardContext";
import type { GeoBoundaryFeatureCollection, LayerAvailabilityItem } from "../../types/api";

const FALLBACK_LAYERS: LayerAvailabilityItem[] = [
  {
    layer_id: "ward_boundaries",
    label: "Greater Bengaluru Ward Boundaries",
    resolution: "Vector (369 wards)",
    domain: "Administrative Boundary",
    status: "available",
    blocker_category: "none",
    reason: "Proposed 2025 Greater Bengaluru Authority ward polygons (EPSG:4326).",
    required_action: "None.",
  },
  {
    layer_id: "landsat_lst",
    label: "Landsat LST",
    resolution: "30m (100m thermal)",
    domain: "Satellite LST",
    status: "unavailable",
    blocker_category: "credentials",
    reason: "Thermal raster not acquired.",
    required_action: "Configure USGS EROS credentials, acquire Landsat raster assets, run Phase 4.",
  },
  {
    layer_id: "modis_lst",
    label: "MODIS LST",
    resolution: "1000m (8-day)",
    domain: "Satellite LST (Separate)",
    status: "unavailable",
    blocker_category: "credentials",
    reason: "Validated MODIS raster not available.",
    required_action: "Configure NASA Earthdata token, acquire MOD11A2 raster, run Phase 4.",
  },
  {
    layer_id: "ndvi",
    label: "NDVI Vegetation",
    resolution: "30m SR bands",
    domain: "Surface Reflectance",
    status: "unavailable",
    blocker_category: "data",
    reason: "Validated reflectance data or processed NDVI output unavailable.",
    required_action: "Acquire Red/NIR SR rasters and run Phase 4.",
  },
  {
    layer_id: "built_up",
    label: "Built-up Areas",
    resolution: "OSM Vector",
    domain: "Urban Form",
    status: "partial",
    blocker_category: "processing",
    reason: "OSM extract validated; ward-level built-up aggregation pending Phase 4.",
    required_action: "Run Phase 4 land-use aggregation.",
  },
  {
    layer_id: "green_spaces",
    label: "Green Spaces",
    resolution: "OSM Vector",
    domain: "Urban Form",
    status: "partial",
    blocker_category: "processing",
    reason: "OSM green-space polygons validated; ward-level ratio pending Phase 4.",
    required_action: "Run Phase 4 land-use aggregation.",
  },
  {
    layer_id: "pop_exposure",
    label: "Population Exposure",
    resolution: "100m WorldPop",
    domain: "Demographic",
    status: "blocked",
    blocker_category: "processing",
    reason: "WorldPop 2020 validated; exposure requires paired satellite LST.",
    required_action: "Complete Phase 4 LST and Phase 5 exposure.",
  },
  {
    layer_id: "hii",
    label: "Heat Inequality Index",
    resolution: "Phase 5 Grid",
    domain: "Composite HII v1.0",
    status: "blocked",
    blocker_category: "processing",
    reason: "Required thermal and exposure inputs are incomplete.",
    required_action: "Complete Phase 4 and Phase 5.",
  },
  {
    layer_id: "cps",
    label: "Cooling Priority",
    resolution: "Phase 6 Grid",
    domain: "Composite CPS v1.0",
    status: "blocked",
    blocker_category: "processing",
    reason: "Required validated indicators are incomplete.",
    required_action: "Complete Phase 5 and Phase 6.",
  },
];

function FitBoundaryControl({
  geojson,
  fitNonce,
}: {
  geojson: GeoBoundaryFeatureCollection;
  fitNonce: number;
}) {
  const map = useMap();
  const fittedBoundaryRef = useRef<string>("");

  useEffect(() => {
    if (!map || !geojson?.features?.length) return;
    const key = `${geojson.features.length}-${fitNonce}`;
    if (fittedBoundaryRef.current === key) return;
    try {
      const layer = L.geoJSON(geojson as unknown as GeoJSON.GeoJsonObject);
      const bounds = layer.getBounds();
      if (bounds.isValid()) {
        map.fitBounds(bounds, { padding: [18, 18] });
        fittedBoundaryRef.current = key;
      }
    } catch {
      // Keep map functional even if bounds check cannot run in non-DOM test mocks
    }
  }, [map, geojson, fitNonce]);

  return null;
}

export function HeatMapPage() {
  const { city, systemStatus } = useDashboard();
  const [selectedLayer, setSelectedLayer] = useState<string>("ward_boundaries");
  const [showBoundaries, setShowBoundaries] = useState<boolean>(true);
  const [showBasemap, setShowBasemap] = useState<boolean>(true);
  const [basemapError, setBasemapError] = useState<boolean>(false);
  const [fullscreen, setFullscreen] = useState<boolean>(false);
  const [fitNonce, setFitNonce] = useState<number>(0);
  const [selectedWard, setSelectedWard] = useState<Record<string, unknown> | null>(null);

  // Boundary loads independently of HII/thermal status and preserves view across global refresh.
  const boundaryQuery = useApiQuery(
    (signal) => fetchCityBoundary(city, signal),
    [city]
  );

  const layerItems = useMemo(() => {
    if (systemStatus?.layer_availability && systemStatus.layer_availability.length > 0) {
      return systemStatus.layer_availability;
    }
    return FALLBACK_LAYERS;
  }, [systemStatus?.layer_availability]);

  const activeLayerMeta =
    layerItems.find((l) => l.layer_id === selectedLayer) ?? layerItems[0];

  const boundaryData = boundaryQuery.data;
  const wardIdField = boundaryData?.ward_id_field || "ward_key";
  const selectedWardId =
    selectedWard && selectedWard[wardIdField] !== undefined
      ? String(selectedWard[wardIdField])
      : null;

  const center: [number, number] = [
    boundaryData?.centroid?.lat ?? 12.976321804198292,
    boundaryData?.centroid?.lon ?? 77.60298712021545,
  ];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-gis-border bg-gis-panel/90 p-4 shadow-panel">
        <div className="flex items-center gap-2.5">
          <Layers className="h-4 w-4 text-gis-accent" aria-hidden="true" />
          <div>
            <h2 className="text-sm font-semibold text-gis-text">
              Geospatial Layer Explorer ({city})
            </h2>
            <p className="text-xs text-gis-muted">
              Selected: {activeLayerMeta.label} · {activeLayerMeta.resolution} ·{" "}
              {activeLayerMeta.domain}
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <StatusBadge
            status={boundaryData ? "available" : boundaryQuery.loading ? "warning" : "unavailable"}
            label={boundaryData ? `${boundaryData.feature_count} wards (${boundaryData.crs})` : "No boundary"}
          />
          <button
            type="button"
            onClick={() => setShowBasemap((b) => !b)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-gis-border bg-gis-elevated px-2.5 py-1 text-xs text-gis-text hover:border-gis-accent"
          >
            <MapIcon className="h-3.5 w-3.5" aria-hidden="true" />
            {showBasemap ? "Hide Basemap" : "Show Basemap"}
          </button>
          <button
            type="button"
            onClick={() => setFitNonce((n) => n + 1)}
            disabled={!boundaryData}
            className="inline-flex items-center gap-1.5 rounded-lg border border-gis-border bg-gis-elevated px-2.5 py-1 text-xs text-gis-text hover:border-gis-accent disabled:opacity-50"
          >
            <Compass className="h-3.5 w-3.5" aria-hidden="true" />
            Fit Boundary
          </button>
          <button
            type="button"
            onClick={() => setFullscreen((f) => !f)}
            aria-label={fullscreen ? "Exit fullscreen map" : "Enter fullscreen map"}
            className="inline-flex items-center gap-1.5 rounded-lg border border-gis-border bg-gis-elevated px-2.5 py-1 text-xs text-gis-text hover:border-gis-accent"
          >
            {fullscreen ? <Minimize2 className="h-3.5 w-3.5" /> : <Maximize2 className="h-3.5 w-3.5" />}
            {fullscreen ? "Exit Fullscreen" : "Fullscreen"}
          </button>
        </div>
      </div>

      {/* Explicit Proposed Boundary Authority Notice */}
      {boundaryData && boundaryData.limitations.length > 0 && (
        <div className="flex items-start gap-2.5 rounded-xl border border-amber-500/30 bg-amber-500/10 px-4 py-2.5 text-xs text-amber-200">
          <Info className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <div>
            <strong>Boundary Provenance Notice:</strong> {boundaryData.limitations[0]}
          </div>
        </div>
      )}

      <div
        className={
          fullscreen
            ? "fixed inset-4 z-50 grid grid-cols-1 gap-4 rounded-xl border border-gis-border bg-gis-bg p-4 lg:grid-cols-4"
            : "grid grid-cols-1 gap-4 lg:grid-cols-4"
        }
      >
        <aside className="flex flex-col gap-3 rounded-xl border border-gis-border bg-gis-panel/90 p-4 lg:col-span-1">
          <div className="flex items-center justify-between">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-gis-muted">
              Scientific Layer Controls
            </h3>
            <label className="flex items-center gap-1.5 text-[11px] text-gis-text">
              <input
                type="checkbox"
                checked={showBoundaries}
                onChange={(e) => setShowBoundaries(e.target.checked)}
                className="accent-gis-accent"
              />
              Wards
            </label>
          </div>

          <div className="space-y-1.5">
            {layerItems.map((layer) => {
              const isSelected = selectedLayer === layer.layer_id;
              return (
                <button
                  key={layer.layer_id}
                  type="button"
                  onClick={() => setSelectedLayer(layer.layer_id)}
                  className={`w-full rounded-lg border px-3 py-2 text-left text-xs transition ${
                    isSelected
                      ? "border-gis-accent/60 bg-gis-accent/15 text-gis-text"
                      : "border-gis-border bg-gis-surface/60 text-gis-muted hover:text-gis-text"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium">{layer.label}</span>
                    <StatusBadge
                      status={layer.status === "available" ? "available" : layer.status === "partial" ? "warning" : "unavailable"}
                      label={layer.status}
                    />
                  </div>
                  <div className="mt-0.5 text-[10px] opacity-80">
                    {layer.resolution} · {layer.domain}
                  </div>
                </button>
              );
            })}
          </div>

          {activeLayerMeta.status !== "available" && (
            <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-[11px] text-amber-200">
              <p className="font-semibold">
                {activeLayerMeta.label} ({activeLayerMeta.status})
              </p>
              <p className="mt-1">{activeLayerMeta.reason}</p>
              <p className="mt-1 text-amber-100/80">
                Required: {activeLayerMeta.required_action}
              </p>
            </div>
          )}

          {/* Map Legend */}
          <div className="rounded-lg border border-gis-border bg-gis-surface/80 p-3 text-[11px] text-gis-muted">
            <p className="font-semibold text-gis-text">Map Legend</p>
            <ul className="mt-2 space-y-1.5">
              <li className="flex items-center gap-2">
                <span className="inline-block h-3 w-3 rounded-sm border border-[#38bdf8] bg-[#0ea5e9]/20" />
                <span>Greater Bengaluru Ward Boundary (369)</span>
              </li>
              <li className="flex items-center gap-2">
                <span className="inline-block h-3 w-3 rounded-sm border-2 border-[#f59e0b] bg-[#f59e0b]/30" />
                <span>Selected Ward</span>
              </li>
            </ul>
            <p className="mt-2 text-[10px]">
              Landsat (30m) and MODIS (1000m) are separate layers; ERA5 air temperature is
              never rendered as satellite LST.
            </p>
          </div>

          {/* Selected Ward Details */}
          <div className="rounded-lg border border-gis-border bg-gis-surface/80 p-3 text-xs">
            <h4 className="font-semibold text-gis-text">Selected Ward Inspector</h4>
            {!selectedWard ? (
              <p className="mt-1.5 text-[11px] text-gis-muted">
                Click any ward polygon on the map to inspect its identifiers and data
                availability.
              </p>
            ) : (
              <dl className="mt-2 space-y-1.5 text-[11px]">
                <div className="flex justify-between gap-2">
                  <dt className="text-gis-muted">Ward ID ({wardIdField})</dt>
                  <dd className="font-mono text-gis-accent">
                    {String(selectedWard[wardIdField] ?? "Unknown")}
                  </dd>
                </div>
                {selectedWard.ward_name !== undefined && (
                  <div className="flex justify-between gap-2">
                    <dt className="text-gis-muted">Ward Name</dt>
                    <dd className="text-right text-gis-text">
                      {String(selectedWard.ward_name)}
                    </dd>
                  </div>
                )}
                {selectedWard.Corporation !== undefined && (
                  <div className="flex justify-between gap-2">
                    <dt className="text-gis-muted">Corporation</dt>
                    <dd className="text-right text-gis-text">
                      {String(selectedWard.Corporation)}
                    </dd>
                  </div>
                )}
                {selectedWard.zone_name !== undefined && (
                  <div className="flex justify-between gap-2">
                    <dt className="text-gis-muted">Zone</dt>
                    <dd className="text-right text-gis-text">
                      {String(selectedWard.zone_name)}
                    </dd>
                  </div>
                )}
                <div className="border-t border-gis-border pt-1.5 text-[10px] text-gis-muted">
                  <div>WorldPop Exposure: Unavailable (Phase 5 pending)</div>
                  <div>OSM Land-Use Ratios: Pending Phase 4 ward aggregation</div>
                  <div>LST / NDVI / HII / CPS: Unavailable (satellite data pending)</div>
                </div>
              </dl>
            )}
          </div>
        </aside>

        <div className="relative min-h-[500px] overflow-hidden rounded-xl border border-gis-border bg-gis-panel lg:col-span-3">
          {boundaryQuery.loading && (
            <div className="p-6">
              <LoadingSkeleton cards={3} heightClass="h-44" />
            </div>
          )}

          {!boundaryQuery.loading && boundaryQuery.error && (
            <div className="flex h-full min-h-[500px] flex-col justify-center p-6">
              <EmptyBlockedState
                title="City spatial boundary unavailable"
                status="error"
                summary={boundaryQuery.error.message}
                onRetry={boundaryQuery.refetch}
              />
            </div>
          )}

          {!boundaryQuery.loading && !boundaryQuery.error && boundaryData && (
            <>
              {basemapError && showBasemap && (
                <div className="absolute left-3 top-3 z-[1000] rounded-lg border border-amber-500/40 bg-gis-bg/90 px-3 py-1.5 text-[11px] text-amber-200 shadow">
                  Basemap tiles failed to load; Bengaluru ward boundary vector remains active.
                </div>
              )}
              <MapContainer
                center={center}
                zoom={11}
                className="h-full min-h-[500px] w-full bg-[#090d16]"
              >
                {showBasemap && (
                  <TileLayer
                    attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
                    url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
                    eventHandlers={{
                      tileerror: () => setBasemapError(true),
                    }}
                  />
                )}
                <FitBoundaryControl geojson={boundaryData.geojson} fitNonce={fitNonce} />
                {showBoundaries && (
                  <GeoJSON
                    key={`${boundaryData.boundary_id}`}
                    data={boundaryData.geojson as unknown as GeoJSON.GeoJsonObject}
                    style={(feature) => {
                      const props = (feature?.properties ?? {}) as Record<string, unknown>;
                      const fid =
                        props[wardIdField] !== undefined ? String(props[wardIdField]) : "";
                      const isActive = selectedWardId !== null && fid === selectedWardId;
                      return {
                        color: isActive ? "#f59e0b" : "#38bdf8",
                        weight: isActive ? 2.5 : 1.1,
                        fillColor: isActive ? "#f59e0b" : "#0ea5e9",
                        fillOpacity: isActive ? 0.3 : 0.1,
                      };
                    }}
                    onEachFeature={(feature, layer) => {
                      const props = (feature?.properties ?? {}) as Record<string, unknown>;
                      const wName = String(props.ward_name ?? props[wardIdField] ?? "Ward");
                      const wKey = String(props[wardIdField] ?? "");
                      const corp = props.Corporation ? ` · ${String(props.Corporation)}` : "";
                      layer.bindTooltip(`${wName} (${wKey}${corp})`, { sticky: true });
                      layer.on({
                        click: () => setSelectedWard(props),
                      });
                    }}
                  />
                )}
              </MapContainer>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
