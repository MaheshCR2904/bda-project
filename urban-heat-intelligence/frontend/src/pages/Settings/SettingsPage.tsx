import { DEFAULT_API_BASE_URL } from "../../api/client";
import { StatusBadge } from "../../components/common/StatusBadge";
import { useDashboard } from "../../hooks/useDashboardContext";

export function SettingsPage() {
  const { city, health, root } = useDashboard();

  return (
    <div className="space-y-5">
      <section className="rounded-xl border border-gis-border bg-gis-panel/90 p-5 shadow-panel">
        <h2 className="text-sm font-semibold text-gis-text">Frontend &amp; API Configuration</h2>
        <dl className="mt-4 grid grid-cols-1 gap-3 text-xs sm:grid-cols-2">
          <div className="rounded-lg border border-gis-border bg-gis-surface/80 p-3">
            <dt className="text-gis-muted">VITE_API_BASE_URL</dt>
            <dd className="mt-1 font-mono text-gis-accent">{DEFAULT_API_BASE_URL}</dd>
          </div>
          <div className="rounded-lg border border-gis-border bg-gis-surface/80 p-3">
            <dt className="text-gis-muted">Active Study City</dt>
            <dd className="mt-1 font-mono text-gis-text">{city}</dd>
          </div>
          <div className="rounded-lg border border-gis-border bg-gis-surface/80 p-3">
            <dt className="text-gis-muted">Backend Configuration Files</dt>
            <dd className="mt-1 flex gap-2">
              <StatusBadge
                status={health?.config_files_present.settings ? "ok" : "failed"}
                label="settings.yaml"
              />
              <StatusBadge
                status={health?.config_files_present.cities ? "ok" : "failed"}
                label="cities.yaml"
              />
            </dd>
          </div>
          <div className="rounded-lg border border-gis-border bg-gis-surface/80 p-3">
            <dt className="text-gis-muted">Project Version</dt>
            <dd className="mt-1 font-mono text-gis-text">{root?.version ?? "0.6.0"}</dd>
          </div>
        </dl>
      </section>

      <section className="rounded-xl border border-gis-border bg-gis-panel/90 p-5 text-xs text-gis-muted shadow-panel">
        <h3 className="text-sm font-semibold text-gis-text">Security &amp; CORS Architecture</h3>
        <p className="mt-2">
          No API tokens, NASA Earthdata passwords, or Copernicus CDS keys are stored or
          exposed in frontend source code. FastAPI enforces restricted origin CORS rules
          configured in <code className="font-mono text-gis-accent">config/settings.yaml</code>.
        </p>
      </section>
    </div>
  );
}
