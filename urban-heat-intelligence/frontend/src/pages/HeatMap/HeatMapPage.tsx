import { Layers, Maximize2, Minimize2 } from "lucide-react";
import { useState } from "react";
import { MapContainer, TileLayer } from "react-leaflet";
import { EmptyBlockedState } from "../../components/common/EmptyBlockedState";
import { StatusBadge } from "../../components/common/StatusBadge";
import { useDashboard } from "../../hooks/useDashboardContext";

interface LayerToggle {
  id: string;
  label: string;
  resolution: string;
  domain: string;
}

const PLANNED_LAYERS: LayerToggle[] = [
  { id: "landsat_lst", label: "Landsat LST", resolution: "30m (100m thermal)", domain: "Satellite LST" },
  { id: "modis_lst", label: "MODIS LST", resolution: "1000m (8-day)", domain: "Satellite LST (Separate)" },
  { id: "ndvi", label: "NDVI Vegetation", resolution: "30m SR bands", domain: "Surface Reflectance" },
  { id: "built_up", label: "Built-up Areas", resolution: "OSM Vector", domain: "Urban Form" },
  { id: "green_spaces", label: "Green Spaces", resolution: "OSM Vector", domain: "Urban Form" },
  { id: "pop_exposure", label: "Population Exposure", resolution: "100m WorldPop", domain: "Demographic" },
  { id: "hii", label: "Heat Inequality Index", resolution: "Phase 5 Grid", domain: "Composite HII v1.0" },
  { id: "cps", label: "Cooling Priority", resolution: "Phase 6 Grid", domain: "Composite CPS v1.0" },
];

export function HeatMapPage() {
  const { city, analyticsStatus, coolingStatus, refreshAll } = useDashboard();
  const [selectedLayer, setSelectedLayer] = useState<string>("landsat_lst");
  const [fullscreen, setFullscreen] = useState(false);

  const hasSpatialResults =
    Boolean(analyticsStatus?.ready) && Boolean(analyticsStatus?.inequality_available);
  const activeLayerMeta = PLANNED_LAYERS.find((l) => l.id === selectedLayer) ?? PLANNED_LAYERS[0];

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-gis-border bg-gis-panel/90 p-4 shadow-panel">
        <div className="flex items-center gap-2.5">
          <Layers className="h-4 w-4 text-gis-accent" aria-hidden="true" />
          <div>
            <h2 className="text-sm font-semibold text-gis-text">
              Geospatial Layer Explorer ({city})
            </h2>
            <p className="text-xs text-gis-muted">
              Selected: {activeLayerMeta.label} · {activeLayerMeta.resolution} · {activeLayerMeta.domain}
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <StatusBadge status={hasSpatialResults ? "ready" : analyticsStatus?.status ?? "blocked"} />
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

      <div
        className={
          fullscreen
            ? "fixed inset-4 z-50 grid grid-cols-1 gap-4 rounded-xl border border-gis-border bg-gis-bg p-4 lg:grid-cols-4"
            : "grid grid-cols-1 gap-4 lg:grid-cols-4"
        }
      >
        <aside className="space-y-3 rounded-xl border border-gis-border bg-gis-panel/90 p-4 lg:col-span-1">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-gis-muted">
            Scientific Layer Controls
          </h3>
          <div className="space-y-1.5">
            {PLANNED_LAYERS.map((layer) => (
              <button
                key={layer.id}
                type="button"
                onClick={() => setSelectedLayer(layer.id)}
                className={`w-full rounded-lg border px-3 py-2 text-left text-xs transition ${
                  selectedLayer === layer.id
                    ? "border-gis-accent/50 bg-gis-accent/15 text-gis-accent"
                    : "border-gis-border bg-gis-surface/60 text-gis-muted hover:text-gis-text"
                }`}
              >
                <div className="font-medium">{layer.label}</div>
                <div className="text-[10px] opacity-80">
                  {layer.resolution} · {layer.domain}
                </div>
              </button>
            ))}
          </div>

          <div className="rounded-lg border border-gis-border bg-gis-surface/80 p-3 text-[11px] text-gis-muted">
            <p className="font-semibold text-gis-text">Resolution &amp; Domain Guard</p>
            <p className="mt-1">
              Landsat (30m) and MODIS (1000m) are maintained as separate layers. ERA5 air
              temperature is never rendered as satellite LST.
            </p>
          </div>
        </aside>

        <div className="relative min-h-[440px] overflow-hidden rounded-xl border border-gis-border bg-gis-panel lg:col-span-3">
          {!hasSpatialResults ? (
            <div className="flex h-full min-h-[440px] flex-col justify-center p-6">
              <EmptyBlockedState
                title="Verified spatial boundary & map layers unavailable"
                status={analyticsStatus?.status ?? "blocked"}
                summary="No guessed Bengaluru municipal polygons, synthetic raster tiles, or fake heatmaps are rendered. Supply an authoritative boundary and validated Phase 2–4 datasets to activate map layers."
                blockers={coolingStatus?.blockers ?? analyticsStatus?.blockers ?? []}
                recommendations={analyticsStatus?.recommendations ?? []}
                onRetry={refreshAll}
              />
            </div>
          ) : (
            <MapContainer
              center={[20.5937, 78.9629]}
              zoom={5}
              className="h-full min-h-[440px] w-full"
            >
              <TileLayer
                attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
                url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png"
              />
            </MapContainer>
          )}
        </div>
      </div>
    </div>
  );
}
