import { Suspense, lazy } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { LoadingSkeleton } from "./components/common/LoadingSkeleton";
import { AppShell } from "./components/layout/AppShell";
import { DashboardProvider } from "./hooks/useDashboardContext";

const OverviewPage = lazy(() =>
  import("./pages/Overview/OverviewPage").then((m) => ({ default: m.OverviewPage }))
);
const HeatMapPage = lazy(() =>
  import("./pages/HeatMap/HeatMapPage").then((m) => ({ default: m.HeatMapPage }))
);
const VegetationPage = lazy(() =>
  import("./pages/Vegetation/VegetationPage").then((m) => ({ default: m.VegetationPage }))
);
const PopulationExposurePage = lazy(() =>
  import("./pages/PopulationExposure/PopulationExposurePage").then((m) => ({
    default: m.PopulationExposurePage,
  }))
);
const HeatInequalityPage = lazy(() =>
  import("./pages/HeatInequality/HeatInequalityPage").then((m) => ({
    default: m.HeatInequalityPage,
  }))
);
const CoolingPriorityPage = lazy(() =>
  import("./pages/CoolingPriority/CoolingPriorityPage").then((m) => ({
    default: m.CoolingPriorityPage,
  }))
);
const TemporalAnalysisPage = lazy(() =>
  import("./pages/TemporalAnalysis/TemporalAnalysisPage").then((m) => ({
    default: m.TemporalAnalysisPage,
  }))
);
const DataSourcesPage = lazy(() =>
  import("./pages/DataSources/DataSourcesPage").then((m) => ({
    default: m.DataSourcesPage,
  }))
);
const SystemStatusPage = lazy(() =>
  import("./pages/SystemStatus/SystemStatusPage").then((m) => ({
    default: m.SystemStatusPage,
  }))
);
const SettingsPage = lazy(() =>
  import("./pages/Settings/SettingsPage").then((m) => ({ default: m.SettingsPage }))
);

export function AppRoutes() {
  return (
    <AppShell>
      <Suspense fallback={<LoadingSkeleton cards={4} />}>
        <Routes>
          <Route path="/" element={<OverviewPage />} />
          <Route path="/heat-map" element={<HeatMapPage />} />
          <Route path="/vegetation" element={<VegetationPage />} />
          <Route path="/exposure" element={<PopulationExposurePage />} />
          <Route path="/inequality" element={<HeatInequalityPage />} />
          <Route path="/cooling-priority" element={<CoolingPriorityPage />} />
          <Route path="/temporal" element={<TemporalAnalysisPage />} />
          <Route path="/data-sources" element={<DataSourcesPage />} />
          <Route path="/system-status" element={<SystemStatusPage />} />
          <Route path="/settings" element={<SettingsPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Suspense>
    </AppShell>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <DashboardProvider>
        <AppRoutes />
      </DashboardProvider>
    </BrowserRouter>
  );
}
