import { getWithRetry } from "./client";
import type {
  CoolingPriorityResponse,
  CoolingRecommendationsResponse,
  CoolingStatusResponse,
  CoolingSummaryResponse,
  CoolingZoneDetailResponse,
} from "../types/api";

export function fetchCoolingStatus(
  city?: string,
  signal?: AbortSignal
): Promise<CoolingStatusResponse> {
  return getWithRetry<CoolingStatusResponse>("/api/cooling/status", {
    params: city ? { city } : undefined,
    signal,
  });
}

export function fetchCoolingPriority(
  params?: {
    city?: string;
    category?: string;
    zone_id?: string;
    limit?: number;
    offset?: number;
  },
  signal?: AbortSignal
): Promise<CoolingPriorityResponse> {
  return getWithRetry<CoolingPriorityResponse>("/api/cooling/priority", {
    params,
    signal,
  });
}

export function fetchCoolingSummary(
  city?: string,
  signal?: AbortSignal
): Promise<CoolingSummaryResponse> {
  return getWithRetry<CoolingSummaryResponse>("/api/cooling/priority/summary", {
    params: city ? { city } : undefined,
    signal,
  });
}

export function fetchCoolingRecommendations(
  params?: {
    city?: string;
    zone_id?: string;
    intervention_type?: string;
    limit?: number;
  },
  signal?: AbortSignal
): Promise<CoolingRecommendationsResponse> {
  return getWithRetry<CoolingRecommendationsResponse>("/api/cooling/recommendations", {
    params,
    signal,
  });
}

export function fetchCoolingZoneDetail(
  zoneId: string,
  city?: string,
  signal?: AbortSignal
): Promise<CoolingZoneDetailResponse> {
  return getWithRetry<CoolingZoneDetailResponse>(
    `/api/cooling/zones/${encodeURIComponent(zoneId)}`,
    {
      params: city ? { city } : undefined,
      signal,
    }
  );
}
