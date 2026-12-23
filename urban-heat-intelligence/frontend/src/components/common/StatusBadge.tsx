interface StatusBadgeProps {
  status: string;
  label?: string;
}

const STYLE_MAP: Record<string, string> = {
  ok: "bg-emerald-500/15 text-emerald-300 border-emerald-500/35",
  ready: "bg-emerald-500/15 text-emerald-300 border-emerald-500/35",
  completed: "bg-emerald-500/15 text-emerald-300 border-emerald-500/35",
  validated: "bg-emerald-500/15 text-emerald-300 border-emerald-500/35",
  downloaded: "bg-sky-500/15 text-sky-300 border-sky-500/35",
  skipped: "bg-slate-500/15 text-slate-300 border-slate-500/35",
  blocked: "bg-amber-500/15 text-amber-300 border-amber-500/35",
  unavailable: "bg-amber-500/15 text-amber-300 border-amber-500/35",
  insufficient_data: "bg-amber-500/15 text-amber-300 border-amber-500/35",
  warning: "bg-amber-500/15 text-amber-300 border-amber-500/35",
  failed: "bg-rose-500/15 text-rose-300 border-rose-500/35",
  error: "bg-rose-500/15 text-rose-300 border-rose-500/35",
};

export function StatusBadge({ status, label }: StatusBadgeProps) {
  const normalized = status.toLowerCase();
  const cls =
    STYLE_MAP[normalized] ?? "bg-slate-500/15 text-slate-300 border-slate-500/35";
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs font-medium tracking-wide ${cls}`}
    >
      <span className="h-1.5 w-1.5 rounded-full bg-current" aria-hidden="true" />
      {label ?? status}
    </span>
  );
}
