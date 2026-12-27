import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { apiClient, clearAuthSessionTokens } from "../api/client";
import { AuthProvider } from "../hooks/useAuth";
import { DashboardProvider } from "../hooks/useDashboardContext";

// Mock Plotly component to avoid requiring canvas/WebGL internals in jsdom
vi.mock("../components/charts/PlotlyChart", () => ({
  PlotlyChart: ({ title, data }: { title: string; data: unknown[] }) => (
    <div data-testid="plotly-chart" data-series-count={data.length}>
      {title}
    </div>
  ),
}));

// Mock React Leaflet primitives so map mount, ward selection, and basemap failure can be verified in jsdom
vi.mock("react-leaflet", () => ({
  MapContainer: ({ children }: { children: unknown }) => (
    <div data-testid="leaflet-map">{children as React.ReactNode}</div>
  ),
  TileLayer: ({
    attribution,
    eventHandlers,
  }: {
    attribution?: string;
    eventHandlers?: { tileerror?: () => void };
  }) => (
    <div data-testid="leaflet-tile-layer" data-attribution={attribution}>
      <button
        type="button"
        data-testid="simulate-tileerror"
        onClick={() => eventHandlers?.tileerror?.()}
      >
        Simulate Tile Error
      </button>
    </div>
  ),
  GeoJSON: ({
    data,
    onEachFeature,
  }: {
    data: { features?: Array<{ properties?: Record<string, unknown> }> };
    onEachFeature?: (feat: unknown, layer: unknown) => void;
  }) => {
    const features = data?.features ?? [];
    return (
      <div data-testid="leaflet-geojson" data-feature-count={features.length}>
        {features.map((feat, idx) => {
          const clickHandlers: Array<() => void> = [];
          const mockLayer = {
            bindTooltip: vi.fn(),
            on: (handlers: { click?: () => void }) => {
              if (handlers.click) clickHandlers.push(handlers.click);
            },
          };
          onEachFeature?.(feat, mockLayer);
          const wardKey = String(feat.properties?.ward_key ?? `ward_${idx}`);
          return (
            <button
              key={wardKey}
              type="button"
              data-testid={`ward-${wardKey}`}
              onClick={() => clickHandlers.forEach((fn) => fn())}
            >
              {wardKey}
            </button>
          );
        })}
      </div>
    );
  },
  useMap: () => ({ fitBounds: vi.fn() }),
}));

const TEST_FIXTURE_ROOT = {
  project_name: "Urban Heat Intelligence & Environmental Inequality Analytics Using Big Data",
  short_name: "urban-heat-intelligence",
  version: "0.6.0",
  phase: "Phase 6",
  default_city: "bengaluru",
  message: "TEST_FIXTURE_ONLY root response",
};

const TEST_FIXTURE_HEALTH = {
  status: "healthy",
  project: "Urban Heat Intelligence",
  environment: "development",
  python_version: "3.14.3",
  configuration_status: "loaded",
  default_city: "bengaluru",
  config_files_present: { settings: true, cities: true },
  timestamp_utc: "2026-04-01T00:00:00+00:00",
};

const TEST_FIXTURE_BLOCKED_STATUS = {
  city: "bengaluru",
  status: "blocked",
  ready: false,
  blockers: [
    "Verified Bengaluru bounding box is missing.",
    "Validated WorldPop dataset is unavailable.",
  ],
  recommendations: [
    "Verify official Bengaluru administrative boundary.",
    "Configure provider credentials in .env.",
  ],
  validated_sources: [],
  dependency_status: { geopandas: true, rasterio: false },
  exposure_available: false,
  inequality_available: false,
  priority_available: false,
  recommendations_available: false,
};

const TEST_FIXTURE_BOUNDARY = {
  city: "bengaluru",
  boundary_id: "bengaluru_greater_bengaluru_wards_2025_validated",
  dataset_name: "Proposed 2025 Greater Bengaluru Authority ward dataset",
  geometry_type: "Polygon",
  crs: "EPSG:4326",
  analysis_crs: "EPSG:32643",
  feature_count: 1,
  ward_id_field: "ward_key",
  bounding_box: {
    min_lon: 77.45,
    min_lat: 12.83,
    max_lon: 77.78,
    max_lat: 13.14,
  },
  centroid: { lat: 12.9763, lon: 77.603 },
  validation_status: "validated_geometry_pending_licence_verification",
  provenance: {},
  limitations: [
    "Proposed 2025 Greater Bengaluru Authority ward dataset (not an officially verified BBMP boundary).",
  ],
  geojson: {
    type: "FeatureCollection",
    features: [
      {
        type: "Feature",
        properties: {
          ward_key: "West_25",
          ward_name: "Vinayaka Layout",
          Corporation: "West",
          zone_name: "Rajarajeshwarinagar",
        },
        geometry: {
          type: "Polygon",
          coordinates: [
            [
              [77.5, 12.9],
              [77.51, 12.9],
              [77.51, 12.91],
              [77.5, 12.91],
              [77.5, 12.9],
            ],
          ],
        },
      },
    ],
  },
};

const TEST_FIXTURE_SYSTEM_STATUS = {
  city: "bengaluru",
  backend: {
    status: "ok",
    environment: "development",
    python_executable: "/home/mahi/.venvs/spark-py312/bin/python",
    python_version: "3.12.16",
    platform_system: "Linux",
    platform_release: "5.15-microsoft-standard-WSL2",
    is_wsl: true,
    expected_wsl_venv: "/home/mahi/.venvs/spark-py312/bin/python",
    runtime_matches_intended_wsl: true,
  },
  geospatial: {
    core_libs_ready: true,
    dependencies: { shapely: true, pyproj: true, geopandas: true, rasterio: true, scipy: true, sedona: false },
  },
  infrastructure: {
    hdfs: { status: "unavailable", namenode_reachable: false, hdfs_cli_found: true, default_fs: "hdfs://localhost:9000", message: "HDFS stopped." },
    spark: { status: "available", pyspark_available: true, pyspark_version: "3.5.10", spark_home: "/home/mahi/spark", master: "local[*]", expected_wsl_venv: "/home/mahi/.venvs/spark-py312/bin/python", message: "PySpark 3.5.10 available." },
  },
  boundary: {
    available: true,
    status: "available",
    city: "bengaluru",
    dataset_name: "Proposed 2025 Greater Bengaluru Authority ward dataset",
    crs: "EPSG:4326",
    feature_count: 369,
    limitations: ["Not an officially verified BBMP boundary."],
  },
  dataset_registry: {
    total_records: 2,
    download_status_counts: { downloaded: 2 },
    validation_status_counts: { validated: 2 },
    validated_sources: ["openstreetmap", "worldpop"],
    sources: [],
  },
  layer_availability: [
    { layer_id: "ward_boundaries", label: "Greater Bengaluru Ward Boundaries", resolution: "Vector", domain: "Administrative", status: "available", blocker_category: "none", reason: "369 wards in EPSG:4326.", required_action: "None." },
    { layer_id: "landsat_lst", label: "Landsat LST", resolution: "30m", domain: "Satellite LST", status: "unavailable", blocker_category: "credentials", reason: "Thermal raster not acquired.", required_action: "Configure USGS EROS credentials." },
  ],
};

function installBlockedApiMocks() {
  return vi.spyOn(apiClient, "get").mockImplementation(async (url: string) => {
    if (url === "/") return { data: TEST_FIXTURE_ROOT };
    if (url === "/api/health") return { data: TEST_FIXTURE_HEALTH };
    if (url === "/api/analytics/status") return { data: TEST_FIXTURE_BLOCKED_STATUS };
    if (url === "/api/cooling/status") return { data: TEST_FIXTURE_BLOCKED_STATUS };
    if (url === "/api/system/status") return { data: TEST_FIXTURE_SYSTEM_STATUS };
    if (url === "/api/geo/boundary") return { data: TEST_FIXTURE_BOUNDARY };
    if (url === "/api/ingestion/report") {
      return {
        data: {
          generated_at_utc: "2026-04-01T00:00:00+00:00",
          city_filter: "bengaluru",
          total_records: 0,
          download_status_counts: {},
          validation_status_counts: {},
          sources_summary: {},
          datasets: [],
        },
      };
    }
    if (url === "/api/ingestion/sources") {
      return {
        data: {
          city: "bengaluru",
          sources: [
            {
              source_name: "landsat",
              category: "satellite_lst",
              official_product: "Landsat 8-9 C2 L2",
              provider: "USGS",
              enabled: true,
              requires_auth: true,
              auth_env_vars: ["EARTHDATA_TOKEN"],
              credentials_configured: false,
              requires_verified_bbox: true,
              ready_for_city: false,
              blockers: ["Verified Bengaluru bounding box unavailable."],
              spatial_resolution: "30m",
              temporal_resolution: "16-day",
              license_attribution: "USGS Public Domain",
            },
          ],
        },
      };
    }
    if (url === "/api/ingestion/datasets") {
      return { data: { count: 0, filters: { source: null, city: "bengaluru" }, datasets: [] } };
    }
    if (url === "/api/analytics/exposure" || url === "/api/analytics/inequality") {
      return {
        data: {
          city: "bengaluru",
          status: "blocked",
          results_available: false,
          blockers: TEST_FIXTURE_BLOCKED_STATUS.blockers,
          recommendations: TEST_FIXTURE_BLOCKED_STATUS.recommendations,
          report: null,
        },
      };
    }
    if (
      url === "/api/cooling/priority" ||
      url === "/api/cooling/priority/summary" ||
      url === "/api/cooling/recommendations"
    ) {
      return {
        data: {
          city: "bengaluru",
          status: "blocked",
          results_available: false,
          results: [],
          report: null,
          blockers: TEST_FIXTURE_BLOCKED_STATUS.blockers,
          recommendations: TEST_FIXTURE_BLOCKED_STATUS.recommendations,
        },
      };
    }
    throw new Error(`Unhandled URL in test mock: ${url}`);
  });
}

function renderAtRoute(route: string) {
  return render(
    <MemoryRouter initialEntries={[route]}>
      <AuthProvider>
        <DashboardProvider>
          <AppRoutes />
        </DashboardProvider>
      </AuthProvider>
    </MemoryRouter>
  );
}

describe("Urban Heat Intelligence Phase 7 Dashboard", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    clearAuthSessionTokens();
    document.cookie = "uhi_csrf_token=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/";
    window.localStorage?.clear?.();
    window.sessionStorage?.clear?.();
  });

  it("connects to health API and displays honest blocked state on Overview without substituting zero", async () => {
    installBlockedApiMocks();
    renderAtRoute("/");

    await waitFor(() => {
      expect(screen.getByText("Average Satellite LST")).toBeInTheDocument();
    });

    expect(screen.getAllByText("Data unavailable").length).toBeGreaterThanOrEqual(4);
    expect(screen.getByText(/Real data unavailable/i)).toBeInTheDocument();
    expect(screen.getByText(/Verified Bengaluru bounding box is missing\./i)).toBeInTheDocument();
    expect(screen.getAllByText(/healthy/i).length).toBeGreaterThanOrEqual(1);
  });

  it("shows loading skeletons before requests settle", () => {
    vi.spyOn(apiClient, "get").mockImplementation(() => new Promise(() => {}));
    const { container } = renderAtRoute("/");
    expect(container.querySelectorAll(".animate-pulse").length).toBeGreaterThan(0);
  });

  it("renders useful error state when backend is unreachable", async () => {
    vi.spyOn(apiClient, "get").mockRejectedValue(new Error("TEST_FIXTURE_ONLY Connection refused"));
    renderAtRoute("/");

    await waitFor(() => {
      expect(screen.getByText(/Backend connection unavailable/i)).toBeInTheDocument();
    });
    expect(screen.getByText(/TEST_FIXTURE_ONLY Connection refused/i)).toBeInTheDocument();
  });

  it("navigates across dashboard pages from sidebar links", async () => {
    installBlockedApiMocks();
    renderAtRoute("/");

    await waitFor(() => {
      expect(screen.getByText("Average Satellite LST")).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("link", { name: "Data Sources" }));
    await waitFor(() => {
      expect(screen.getByText(/Landsat 8-9 C2 L2/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("link", { name: "System Status" }));
    await waitFor(() => {
      expect(screen.getByText(/Backend Runtime/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("link", { name: "Vegetation Analysis" }));
    await waitFor(() => {
      expect(
        screen.getByText(/NDVI & vegetation observations unavailable/i)
      ).toBeInTheDocument();
    });
  });

  it("renders HeatMap Bengaluru boundary independently of HII/thermal status, supports ward selection, and survives basemap errors", async () => {
    installBlockedApiMocks();
    renderAtRoute("/heat-map");

    await waitFor(
      () => {
        expect(screen.getByTestId("leaflet-map")).toBeInTheDocument();
      },
      { timeout: 5000 }
    );
    expect(screen.getByTestId("leaflet-geojson")).toBeInTheDocument();

    // Select a ward polygon and inspect properties without zero-imputation.
    fireEvent.click(screen.getByTestId("ward-West_25"));
    expect(screen.getByText("Vinayaka Layout")).toBeInTheDocument();
    expect(screen.getByText("West")).toBeInTheDocument();
    expect(screen.getByText(/WorldPop Exposure: Unavailable/i)).toBeInTheDocument();

    // Select an unavailable analytical layer and confirm honest blocker reason.
    fireEvent.click(screen.getByRole("button", { name: /Landsat LST/i }));
    expect(screen.getByText(/Thermal raster not acquired\./i)).toBeInTheDocument();

    // Simulate external basemap tile error: ward boundary remains active.
    fireEvent.click(screen.getByTestId("simulate-tileerror"));
    expect(
      screen.getByText(/Basemap tiles failed to load; Bengaluru ward boundary vector remains active\./i)
    ).toBeInTheDocument();
    expect(screen.getByTestId("leaflet-geojson")).toBeInTheDocument();
  });

  it("shows explicit boundary error state when boundary API fails", async () => {
    vi.spyOn(apiClient, "get").mockImplementation(async (url: string) => {
      if (url === "/") return { data: TEST_FIXTURE_ROOT };
      if (url === "/api/health") return { data: TEST_FIXTURE_HEALTH };
      if (url === "/api/analytics/status") return { data: TEST_FIXTURE_BLOCKED_STATUS };
      if (url === "/api/cooling/status") return { data: TEST_FIXTURE_BLOCKED_STATUS };
      if (url === "/api/system/status") return { data: TEST_FIXTURE_SYSTEM_STATUS };
      if (url === "/api/geo/boundary") throw new Error("Boundary GeoJSON missing");
      return { data: {} };
    });

    renderAtRoute("/heat-map");
    await waitFor(
      () => {
        expect(screen.getByText(/City spatial boundary unavailable/i)).toBeInTheDocument();
      },
      { timeout: 5000 }
    );
  });

  it("propagates global refresh to Overview and SystemStatus infrastructure checks", async () => {
    const spy = installBlockedApiMocks();
    renderAtRoute("/");

    await waitFor(() => {
      expect(screen.getByText("Average Satellite LST")).toBeInTheDocument();
    });
    const callsBefore = spy.mock.calls.length;
    fireEvent.click(screen.getByRole("button", { name: /Refresh dashboard data/i }));
    await waitFor(() => {
      expect(spy.mock.calls.length).toBeGreaterThan(callsBefore);
    });

    fireEvent.click(screen.getByRole("link", { name: "System Status" }));
    await waitFor(() => {
      expect(screen.getByText(/Intended WSL2 spark-py312/i)).toBeInTheDocument();
      expect(screen.getByText(/PySpark 3.5.10 available/i)).toBeInTheDocument();
    });
  });

  it("renders HeatInequalityPage using isolated TEST_FIXTURE_ONLY backend data", async () => {
    vi.spyOn(apiClient, "get").mockImplementation(async (url: string) => {
      if (url === "/") return { data: TEST_FIXTURE_ROOT };
      if (url === "/api/health") return { data: TEST_FIXTURE_HEALTH };
      if (url === "/api/analytics/status" || url === "/api/cooling/status") {
        return { data: { ...TEST_FIXTURE_BLOCKED_STATUS, status: "ready", ready: true, blockers: [] } };
      }
      if (url === "/api/analytics/inequality") {
        return {
          data: {
            city: "bengaluru",
            status: "ready",
            results_available: true,
            report: {
              status: "completed",
              computed_at_utc: "2026-04-01T00:00:00+00:00",
              lst_sensor: "landsat",
              completeness: {
                total_zones: 3,
                valid_zones: 2,
                excluded_zones: 1,
                completeness_ratio: 0.667,
                min_required_completeness_ratio: 0.5,
              },
              methodology: {
                name: "Composite Heat Inequality Index (HII v1.0)",
                normalization: "min_max",
                configured_weights: {
                  heat: 0.4,
                  population: 0.3,
                  vegetation_deficit: 0.2,
                  built_up: 0.1,
                },
                limitations: ["TEST_FIXTURE_ONLY limitation"],
              },
              summary: {
                mean_hii_score: 0.625,
                median_hii_score: 0.625,
                min_hii_score: 0.45,
                max_hii_score: 0.8,
                std_hii_score: 0.175,
                tier_counts: { High: 1, Moderate: 1 },
                zero_variance_components: [],
              },
              zones: [
                {
                  zone_id: "TEST_FIXTURE_ONLY_Z1",
                  lst_c: 39.2,
                  population_sum: 12000,
                  ndvi_mean: 0.12,
                  hii_score: 0.8,
                  hii_tier: "High",
                  hii_status: "valid",
                  exclusion_reasons: [],
                },
                {
                  zone_id: "TEST_FIXTURE_ONLY_Z2",
                  lst_c: 35.1,
                  population_sum: 8000,
                  ndvi_mean: 0.28,
                  hii_score: 0.45,
                  hii_tier: "Moderate",
                  hii_status: "valid",
                  exclusion_reasons: [],
                },
              ],
              excluded_zones_detail: [
                { zone_id: "TEST_FIXTURE_ONLY_Z3", exclusion_reasons: ["missing_population"] },
              ],
            },
          },
        };
      }
      return { data: {} };
    });

    renderAtRoute("/inequality");
    await waitFor(() => {
      expect(screen.getByText("0.625")).toBeInTheDocument();
    });
    expect(screen.getByText("TEST_FIXTURE_ONLY_Z3")).toBeInTheDocument();
    expect(screen.getAllByTestId("plotly-chart").length).toBeGreaterThanOrEqual(1);
  });

  it("renders CoolingPriorityPage with backend CPS data, filters, and mandatory disclaimer", async () => {
    const getSpy = vi.spyOn(apiClient, "get").mockImplementation(async (url: string, cfg) => {
      if (url === "/") return { data: TEST_FIXTURE_ROOT };
      if (url === "/api/health") return { data: TEST_FIXTURE_HEALTH };
      if (url === "/api/analytics/status" || url === "/api/cooling/status") {
        return { data: { ...TEST_FIXTURE_BLOCKED_STATUS, status: "ready", ready: true, blockers: [] } };
      }
      if (url === "/api/cooling/priority/summary") {
        return {
          data: {
            city: "bengaluru",
            status: "ready",
            results_available: true,
            summary: {
              eligible_zones_ranked: 2,
              excluded_zones_count: 0,
              mean_cps: 74.5,
              median_cps: 74.5,
              min_cps: 62.0,
              max_cps: 87.0,
              category_counts: {
                "Very High Priority": 1,
                "High Priority": 1,
                "Medium Priority": 0,
                "Low Priority": 0,
              },
              zero_variance_components: [],
              top_priority_zone_id: "TEST_FIXTURE_ONLY_CPS1",
            },
          },
        };
      }
      if (url === "/api/cooling/priority") {
        const cat = (cfg?.params as { category?: string } | undefined)?.category;
        const rows = [
          {
            zone_id: "TEST_FIXTURE_ONLY_CPS1",
            cooling_priority_score: 87.0,
            priority_rank: 1,
            priority_category: "Very High Priority",
            status: "ranked",
            exclusion_reasons: [],
            lst_c: 40.2,
            population_exposure_metric: 15000,
            ndvi_mean: 0.1,
            hii_score: 0.82,
          },
          {
            zone_id: "TEST_FIXTURE_ONLY_CPS2",
            cooling_priority_score: 62.0,
            priority_rank: 2,
            priority_category: "High Priority",
            status: "ranked",
            exclusion_reasons: [],
            lst_c: 36.4,
            population_exposure_metric: 9500,
            ndvi_mean: 0.24,
            hii_score: 0.54,
          },
        ].filter((r) => !cat || r.priority_category === cat);
        return {
          data: {
            city: "bengaluru",
            status: "ready",
            results_available: true,
            total_matching: rows.length,
            results: rows,
          },
        };
      }
      if (url === "/api/cooling/recommendations") {
        return {
          data: {
            city: "bengaluru",
            status: "ready",
            results_available: true,
            results: [
              {
                zone_id: "TEST_FIXTURE_ONLY_CPS1",
                priority_rank: 1,
                priority_category: "Very High Priority",
                cooling_priority_score: 87.0,
                intervention_type: "urban_tree_plantation",
                intervention_label: "Urban Tree Plantation",
                justification: "TEST_FIXTURE_ONLY high heat and low NDVI",
                supporting_indicators: { ndvi_mean: 0.1 },
                limitations: "Requires field verification",
                recommendation_status: "preliminary_analytical_suggestion",
              },
            ],
          },
        };
      }
      return { data: {} };
    });

    renderAtRoute("/cooling-priority");
    await waitFor(() => {
      expect(screen.getByText("TEST_FIXTURE_ONLY_CPS1")).toBeInTheDocument();
    });

    expect(
      screen.getByText(/not official government intervention decisions/i)
    ).toBeInTheDocument();

    const categorySelect = screen.getByLabelText("Filter by priority category");
    fireEvent.change(categorySelect, { target: { value: "Very High Priority" } });

    await waitFor(() => {
      expect(getSpy).toHaveBeenCalledWith(
        "/api/cooling/priority",
        expect.objectContaining({
          params: expect.objectContaining({ category: "Very High Priority" }),
        })
      );
    });
  });

  it("handles Login, Registration, ProtectedRoute redirect, 403 Forbidden, and Logout without storing secrets in browser storage", async () => {
    installBlockedApiMocks();
    const postSpy = vi.spyOn(apiClient, "post").mockImplementation(async (url: string) => {
      if (url === "/api/auth/login") {
        return {
          data: {
            access_token: "test_access_jwt_1",
            token_type: "bearer",
            expires_in: 900,
            csrf_token: "test_csrf_1",
            user: {
              id: "u1",
              full_name: "Alice Standard",
              email: "alice@example.edu",
              role: "standard_user",
              account_status: "active",
              created_at: "2026-12-24T00:00:00+00:00",
            },
          },
        };
      }
      if (url === "/api/auth/register") {
        return {
          data: {
            access_token: "test_access_jwt_reg",
            token_type: "bearer",
            expires_in: 900,
            csrf_token: "test_csrf_reg",
            user: {
              id: "u2",
              full_name: "Bob Student",
              email: "bob@example.edu",
              role: "standard_user",
              account_status: "active",
              created_at: "2026-12-24T00:00:00+00:00",
            },
          },
        };
      }
      if (url === "/api/auth/logout") {
        return { data: { status: "logged_out" } };
      }
      throw new Error(`Unexpected POST in test: ${url}`);
    });

    // Unauthenticated visit to /profile redirects to /login
    renderAtRoute("/profile");
    const emailInput = await screen.findByLabelText(/Email Address/i, {}, { timeout: 5000 });
    expect(screen.getByRole("link", { name: "Login" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Register" })).toBeInTheDocument();

    fireEvent.change(emailInput, {
      target: { value: "alice@example.edu" },
    });
    fireEvent.change(screen.getByLabelText(/^Password$/i), {
      target: { value: "StrongPass#2026" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Sign In/i }));

    await waitFor(
      () => {
        expect(screen.getByText(/User Account & Profile/i)).toBeInTheDocument();
      },
      { timeout: 5000 }
    );
    expect(screen.getByText("alice@example.edu")).toBeInTheDocument();
    expect(window.localStorage?.length ?? 0).toBe(0);
    expect(window.sessionStorage?.length ?? 0).toBe(0);
    expect(screen.queryByRole("link", { name: "Admin Console" })).not.toBeInTheDocument();

    // Logout clears authenticated navigation cleanly
    fireEvent.click(screen.getByRole("button", { name: "Logout" }));
    await waitFor(() => {
      expect(postSpy).toHaveBeenCalledWith("/api/auth/logout");
      expect(screen.getByRole("link", { name: "Login" })).toBeInTheDocument();
    });

    // Navigate to Register and complete standard_user signup
    fireEvent.click(screen.getByRole("link", { name: "Register" }));
    const fullNameInput = await screen.findByLabelText(/Full Name/i, {}, { timeout: 5000 });
    fireEvent.change(fullNameInput, { target: { value: "Bob Student" } });
    fireEvent.change(screen.getByLabelText(/Email Address/i), {
      target: { value: "bob@example.edu" },
    });
    fireEvent.change(screen.getByLabelText(/^Password \(8\+ chars/i), {
      target: { value: "StrongPass#2026" },
    });
    fireEvent.change(screen.getByLabelText(/Confirm Password/i), {
      target: { value: "StrongPass#2026" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^Register$/i }));

    await waitFor(
      () => {
        expect(screen.getByText(/User Account & Profile/i)).toBeInTheDocument();
      },
      { timeout: 5000 }
    );
    expect(screen.getByText("bob@example.edu")).toBeInTheDocument();
    expect(window.localStorage?.length ?? 0).toBe(0);
    expect(window.sessionStorage?.length ?? 0).toBe(0);
  });

  it("restores Admin session via refresh cookie and denies standard_user with 403 Forbidden on /admin", async () => {
    installBlockedApiMocks();
    document.cookie = "uhi_csrf_token=csrf_restore_123; path=/";
    vi.spyOn(apiClient, "post").mockImplementation(async (url: string) => {
      if (url === "/api/auth/refresh") {
        return {
          data: {
            access_token: "restored_std_jwt",
            token_type: "bearer",
            expires_in: 900,
            csrf_token: "csrf_restore_456",
            user: {
              id: "u1",
              full_name: "Alice Standard",
              email: "alice@example.edu",
              role: "standard_user",
              account_status: "active",
              created_at: "2026-12-24T00:00:00+00:00",
            },
          },
        };
      }
      return { data: {} };
    });

    renderAtRoute("/admin");
    await waitFor(
      () => {
        expect(screen.getByText(/403 — Access Forbidden/i)).toBeInTheDocument();
      },
      { timeout: 5000 }
    );
  });

  it("preserves honest Data unavailable states without zero-substitution even when user is authenticated", async () => {
    installBlockedApiMocks();
    document.cookie = "uhi_csrf_token=csrf_gate_check; path=/";
    vi.spyOn(apiClient, "post").mockImplementation(async (url: string) => {
      if (url === "/api/auth/refresh") {
        return {
          data: {
            access_token: "analyst_jwt_token",
            token_type: "bearer",
            expires_in: 900,
            csrf_token: "csrf_gate_check_2",
            user: {
              id: "u_analyst",
              full_name: "Dr. Priya Analyst",
              email: "priya.analyst@example.edu",
              role: "analyst",
              account_status: "active",
              created_at: "2026-12-24T00:00:00+00:00",
            },
          },
        };
      }
      return { data: {} };
    });

    renderAtRoute("/");
    await waitFor(
      () => {
        expect(screen.getByText("Average Satellite LST")).toBeInTheDocument();
      },
      { timeout: 5000 }
    );

    expect(screen.getByText("Dr. Priya Analyst")).toBeInTheDocument();
    expect(screen.getAllByText("Data unavailable").length).toBeGreaterThanOrEqual(4);
    expect(screen.queryByText("0.00 °C")).not.toBeInTheDocument();
  });
});
