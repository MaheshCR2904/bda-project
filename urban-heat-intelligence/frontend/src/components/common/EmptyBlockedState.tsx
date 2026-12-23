import { AlertTriangle, RefreshCw, ShieldAlert } from "lucide-react";
import { StatusBadge } from "./StatusBadge";

interface EmptyBlockedStateProps {
  title?: string;
  status?: string;
  summary?: string;
  blockers?: string[];
  recommendations?: string[];
  onRetry?: () => void;
}

export function EmptyBlockedState({
  title = "Real data unavailable",
  status = "blocked",
  summary = "Analytical results cannot be displayed until real-data prerequisites are satisfied.",
  blockers = [],
  recommendations = [],
  onRetry,
}: EmptyBlockedStateProps) {
  const isError = status.toLowerCase() === "error";
  const Icon = isError ? AlertTriangle : ShieldAlert;

  return (
    <section
      className="rounded-xl border border-gis-border bg-gis-panel/90 p-6 shadow-panel"
      aria-live="polite"
    >
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="flex items-start gap-3">
          <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-2.5 text-amber-300">
            <Icon className="h-5 w-5" aria-hidden="true" />
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2.5">
              <h2 className="text-base font-semibold text-gis-text">{title}</h2>
              <StatusBadge status={status} />
            </div>
            <p className="mt-1 text-sm text-gis-muted">{summary}</p>
          </div>
        </div>
        {onRetry && (
          <button
            type="button"
            onClick={onRetry}
            className="inline-flex items-center gap-1.5 rounded-lg border border-gis-border bg-gis-elevated px-3 py-1.5 text-xs font-medium text-gis-text transition hover:border-gis-accent/60 hover:text-gis-accent"
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            Retry
          </button>
        )}
      </div>

      {blockers.length > 0 && (
        <div className="mt-5 rounded-lg border border-gis-border bg-gis-surface/80 p-4">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-amber-300">
            Active Blockers Reported by Backend
          </h3>
          <ul className="mt-2 list-disc space-y-1 pl-5 text-xs text-gis-text/90">
            {blockers.map((item, idx) => (
              <li key={idx}>{item}</li>
            ))}
          </ul>
        </div>
      )}

      {recommendations.length > 0 && (
        <div className="mt-3 rounded-lg border border-gis-border bg-gis-surface/60 p-4">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-gis-accent">
            Required Actions to Activate
          </h3>
          <ul className="mt-2 list-disc space-y-1 pl-5 text-xs text-gis-muted">
            {recommendations.map((item, idx) => (
              <li key={idx}>{item}</li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
