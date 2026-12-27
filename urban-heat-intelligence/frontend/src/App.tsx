import { Suspense, lazy } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { ProtectedRoute } from "./components/auth/ProtectedRoute";
import { LoadingSkeleton } from "./components/common/LoadingSkeleton";
import { AppShell } from "./components/layout/AppShell";
import { AuthProvider } from "./hooks/useAuth";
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
const LoginPage = lazy(() =>
  import("./pages/Auth/LoginPage").then((m) => ({ default: m.LoginPage }))
);
const RegisterPage = lazy(() =>
  import("./pages/Auth/RegisterPage").then((m) => ({ default: m.RegisterPage }))
);
const ProfilePage = lazy(() =>
  import("./pages/Profile/ProfilePage").then((m) => ({ default: m.ProfilePage }))
);
const AdminPage = lazy(() =>
  import("./pages/Admin/AdminPage").then((m) => ({ default: m.AdminPage }))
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
          <Route path="/login" element={<LoginPage />} />
          <Route path="/register" element={<RegisterPage />} />
          <Route
            path="/profile"
            element={
              <ProtectedRoute>
                <ProfilePage />
              </ProtectedRoute>
            }
          />
          <Route
            path="/admin"
            element={
              <ProtectedRoute allowedRoles={["admin"]}>
                <AdminPage />
              </ProtectedRoute>
            }
          />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </Suspense>
    </AppShell>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <DashboardProvider>
          <AppRoutes />
        </DashboardProvider>
      </AuthProvider>
    </BrowserRouter>
  );
}
