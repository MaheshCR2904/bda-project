import { Menu, RefreshCw } from "lucide-react";
import { useLocation } from "react-router-dom";
import { useDashboard } from "../../hooks/useDashboardContext";
import { NAV_ITEMS } from "../../routes/navigation";
import { formatUtcTimestamp } from "../../utils/formatters";
import { StatusBadge } from "../common/StatusBadge";

interface TopBarProps {
  onOpenMobileMenu: () => void;
}

export function TopBar({ onOpenMobileMenu }: TopBarProps) {
  const { pathname } = useLocation();
  const {
    city,
    setCity,
    availableCities,
    refreshAll,
    health,
    analyticsStatus,
    loading,
    error,
    lastUpdatedUtc,
  } = useDashboard();

  const currentNav = NAV_ITEMS.find((item) => item.path === pathname) ?? NAV_ITEMS[0];
  const backendStatus = error ? "error" : health?.status ?? "unavailable";
  const dataStatus = analyticsStatus?.ready ? "ready" : analyticsStatus?.status ?? "blocked";

  return (
    <header className="sticky top-0 z-30 flex min-h-14 flex-wrap items-center justify-between gap-3 border-b border-gis-border bg-gis-surface/90 px-4 py-2 backdrop-blur-md">
      <div className="flex items-center gap-3">
        <button
          type="button"
          onClick={onOpenMobileMenu}
          aria-label="Open navigation menu"
          className="rounded-lg border border-gis-border p-1.5 text-gis-muted hover:text-gis-text lg:hidden"
        >
          <Menu className="h-4 w-4" />
        </button>
        <div>
          <h1 className="text-sm font-semibold text-gis-text md:text-base">
            {currentNav.shortTitle}
          </h1>
          {lastUpdatedUtc && (
            <p className="text-[11px] text-gis-subtle">
              Last API update: {formatUtcTimestamp(lastUpdatedUtc)}
            </p>
          )}
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-2.5">
        <label className="flex items-center gap-1.5 text-xs text-gis-muted">
          <span className="hidden sm:inline">Study City:</span>
          <select
            aria-label="Select study city"
            value={city}
            onChange={(e) => setCity(e.target.value)}
            className="rounded-lg border border-gis-border bg-gis-panel px-2.5 py-1 text-xs text-gis-text focus:border-gis-accent focus:outline-none"
          >
            {availableCities.map((c) => (
              <option key={c.id} value={c.id}>
                {c.label}
              </option>
            ))}
          </select>
        </label>

        <div className="hidden items-center gap-2 md:flex">
          <span className="text-[11px] text-gis-subtle">Backend:</span>
          <StatusBadge status={backendStatus} label={error ? "offline" : backendStatus} />
          <span className="text-[11px] text-gis-subtle">Data Gate:</span>
          <StatusBadge status={dataStatus} />
        </div>

        <button
          type="button"
          onClick={refreshAll}
          disabled={loading}
          aria-label="Refresh dashboard data"
          className="inline-flex items-center gap-1.5 rounded-lg border border-gis-border bg-gis-panel px-2.5 py-1 text-xs font-medium text-gis-text transition hover:border-gis-accent/60 hover:text-gis-accent disabled:opacity-50"
        >
          <RefreshCw
            className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`}
            aria-hidden="true"
          />
          <span className="hidden sm:inline">Refresh</span>
        </button>
      </div>
    </header>
  );
}
