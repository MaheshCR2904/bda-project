import { Info } from "lucide-react";
import { useState } from "react";

interface KpiCardProps {
  title: string;
  value: string;
  unit?: string;
  source: string;
  tooltip: string;
  accent?: "default" | "thermal" | "vegetation" | "accent" | "warning";
}

const ACCENT_BORDER: Record<NonNullable<KpiCardProps["accent"]>, string> = {
  default: "border-t-gis-border",
  thermal: "border-t-gis-thermal",
  vegetation: "border-t-gis-vegetation",
  accent: "border-t-gis-accent",
  warning: "border-t-gis-warning",
};

export function KpiCard({
  title,
  value,
  unit,
  source,
  tooltip,
  accent = "default",
}: KpiCardProps) {
  const [showTip, setShowTip] = useState(false);
  const isUnavailable = value === "Data unavailable";

  return (
    <article
      className={`relative rounded-xl border border-gis-border border-t-2 ${ACCENT_BORDER[accent]} bg-gis-panel/90 p-4 shadow-panel`}
    >
      <div className="flex items-start justify-between gap-2">
        <h3 className="text-xs font-medium uppercase tracking-wider text-gis-muted">
          {title}
        </h3>
        <button
          type="button"
          onClick={() => setShowTip((s) => !s)}
          onBlur={() => setShowTip(false)}
          aria-label={`Methodology info for ${title}`}
          className="rounded p-0.5 text-gis-subtle transition hover:text-gis-accent"
          title={tooltip}
        >
          <Info className="h-3.5 w-3.5" aria-hidden="true" />
        </button>
      </div>

      <div className="mt-2.5 flex items-baseline gap-1.5">
        <span
          className={
            isUnavailable
              ? "text-sm font-medium text-amber-300"
              : "font-mono text-2xl font-semibold text-gis-text"
          }
        >
          {value}
        </span>
        {!isUnavailable && unit && (
          <span className="text-xs text-gis-muted">{unit}</span>
        )}
      </div>

      <p className="mt-2 truncate text-[11px] text-gis-subtle">Source: {source}</p>

      {showTip && (
        <div
          role="tooltip"
          className="absolute right-3 top-10 z-20 w-64 rounded-lg border border-gis-border bg-gis-bg p-2.5 text-xs text-gis-text shadow-xl"
        >
          {tooltip}
        </div>
      )}
    </article>
  );
}
