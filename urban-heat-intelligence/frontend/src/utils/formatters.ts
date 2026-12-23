/**
 * Honest value formatters: NEVER substitutes 0 for missing/null/NaN values.
 */
export function formatMetric(
  value: number | null | undefined,
  decimals = 2,
  suffix = ""
): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "Data unavailable";
  }
  const formatted = value.toLocaleString(undefined, {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
  return suffix ? `${formatted} ${suffix}` : formatted;
}

export function formatInteger(value: number | null | undefined): string {
  if (value === null || value === undefined || !Number.isFinite(value)) {
    return "Data unavailable";
  }
  return Math.round(value).toLocaleString();
}

export function formatBytes(bytes: number | null | undefined): string {
  if (bytes === null || bytes === undefined || !Number.isFinite(bytes)) {
    return "Unavailable";
  }
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function formatUtcTimestamp(isoString: string | null | undefined): string {
  if (!isoString) return "Unavailable";
  const dt = new Date(isoString);
  if (Number.isNaN(dt.getTime())) return isoString;
  return dt.toISOString().replace("T", " ").slice(0, 19) + " UTC";
}
