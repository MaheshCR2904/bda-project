import { getWithRetry } from "./client";
import type {
  IngestionDatasetsResponse,
  IngestionReportResponse,
  IngestionSourcesResponse,
  IntegrityVerifyResponse,
} from "../types/api";

export function fetchIngestionSources(
  city?: string,
  signal?: AbortSignal
): Promise<IngestionSourcesResponse> {
  return getWithRetry<IngestionSourcesResponse>("/api/ingestion/sources", {
    params: city ? { city } : undefined,
    signal,
  });
}

export function fetchIngestionDatasets(
  params?: { source?: string; city?: string },
  signal?: AbortSignal
): Promise<IngestionDatasetsResponse> {
  return getWithRetry<IngestionDatasetsResponse>("/api/ingestion/datasets", {
    params,
    signal,
  });
}

export function fetchIngestionReport(
  city?: string,
  signal?: AbortSignal
): Promise<IngestionReportResponse> {
  return getWithRetry<IngestionReportResponse>("/api/ingestion/report", {
    params: city ? { city } : undefined,
    signal,
  });
}

export function verifyIngestionChecksums(
  city?: string,
  forceRehash = true,
  signal?: AbortSignal
): Promise<IntegrityVerifyResponse> {
  return getWithRetry<IntegrityVerifyResponse>("/api/ingestion/verify", {
    params: {
      ...(city ? { city } : {}),
      force_rehash: forceRehash,
    },
    timeout: 60000,
    signal,
  });
}
