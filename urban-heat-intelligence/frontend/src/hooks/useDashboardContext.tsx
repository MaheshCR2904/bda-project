import { createContext, useCallback, useContext, useState, type ReactNode } from "react";
import { fetchAnalyticsStatus } from "../api/analytics";
import { fetchCoolingStatus } from "../api/cooling";
import { fetchHealth, fetchRoot, fetchSystemStatus } from "../api/health";
import type { ApiErrorInfo } from "../api/client";
import type {
  AnalyticsStatusResponse,
  CoolingStatusResponse,
  HealthResponse,
  RootResponse,
  SystemStatusResponse,
} from "../types/api";
import { useApiQuery } from "./useApiQuery";

interface DashboardContextValue {
  city: string;
  setCity: (cityId: string) => void;
  availableCities: { id: string; label: string }[];
  refreshTick: number;
  refreshAll: () => void;
  root: RootResponse | null;
  health: HealthResponse | null;
  analyticsStatus: AnalyticsStatusResponse | null;
  coolingStatus: CoolingStatusResponse | null;
  systemStatus: SystemStatusResponse | null;
  systemStatusLoading: boolean;
  systemStatusError: ApiErrorInfo | null;
  loading: boolean;
  error: ApiErrorInfo | null;
  lastUpdatedUtc: string | null;
}

const DashboardContext = createContext<DashboardContextValue | null>(null);

export function DashboardProvider({ children }: { children: ReactNode }) {
  const [city, setCity] = useState<string>("bengaluru");
  const [refreshTick, setRefreshTick] = useState(0);

  const refreshAll = useCallback(() => {
    setRefreshTick((t) => t + 1);
  }, []);

  const healthQuery = useApiQuery(
    async (signal) => {
      const [root, health] = await Promise.all([fetchRoot(signal), fetchHealth(signal)]);
      return { root, health };
    },
    [refreshTick]
  );

  const gateQuery = useApiQuery(
    async (signal) => {
      const [analyticsStatus, coolingStatus] = await Promise.all([
        fetchAnalyticsStatus(city, signal),
        fetchCoolingStatus(city, signal),
      ]);
      return { analyticsStatus, coolingStatus };
    },
    [city, refreshTick]
  );

  const systemQuery = useApiQuery(
    (signal) => fetchSystemStatus(city, refreshTick > 0, signal),
    [city, refreshTick]
  );

  const defaultCity = healthQuery.data?.health.default_city || "bengaluru";
  const availableCities = [
    {
      id: defaultCity,
      label: defaultCity.charAt(0).toUpperCase() + defaultCity.slice(1) + " (Configured)",
    },
  ];

  const value: DashboardContextValue = {
    city,
    setCity,
    availableCities,
    refreshTick,
    refreshAll,
    root: healthQuery.data?.root ?? null,
    health: healthQuery.data?.health ?? null,
    analyticsStatus: gateQuery.data?.analyticsStatus ?? null,
    coolingStatus: gateQuery.data?.coolingStatus ?? null,
    systemStatus: systemQuery.data ?? null,
    systemStatusLoading: systemQuery.loading,
    systemStatusError: systemQuery.error,
    loading: healthQuery.loading || gateQuery.loading,
    error: healthQuery.error || gateQuery.error,
    lastUpdatedUtc:
      healthQuery.data?.health.timestamp_utc ??
      gateQuery.lastUpdatedUtc ??
      healthQuery.lastUpdatedUtc,
  };

  return <DashboardContext.Provider value={value}>{children}</DashboardContext.Provider>;
}

export function useDashboard(): DashboardContextValue {
  const ctx = useContext(DashboardContext);
  if (!ctx) {
    throw new Error("useDashboard must be used within a DashboardProvider.");
  }
  return ctx;
}
