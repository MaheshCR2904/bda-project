export function LoadingSkeleton({
  cards = 4,
  heightClass = "h-28",
}: {
  cards?: number;
  heightClass?: string;
}) {
  return (
    <div
      className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4"
      aria-busy="true"
      aria-label="Loading data"
    >
      {Array.from({ length: cards }).map((_, idx) => (
        <div
          key={idx}
          className={`${heightClass} animate-pulse rounded-xl border border-gis-border bg-gis-panel/70 p-4`}
        >
          <div className="h-3 w-28 rounded bg-gis-elevated" />
          <div className="mt-4 h-6 w-20 rounded bg-gis-elevated" />
          <div className="mt-3 h-2.5 w-36 rounded bg-gis-elevated" />
        </div>
      ))}
    </div>
  );
}
