import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AppRoutes } from "../App";
import { apiClient } from "../api/client";
import { DashboardProvider } from "../hooks/useDashboardContext";

// Mock Plotly component to avoid requiring canvas/WebGL internals in jsdom
vi.mock("../components/charts/PlotlyChart", () => ({
  PlotlyChart: ({ title, data }: { title: string; data: unknown[] }) => (
    <div data-testid="plotly-chart" data-series-count={data.length}>
      {title}
    </div>
  ),
}));

// Mock React Leaflet primitives so map mount can be verified cleanly in jsdom
vi.mock("react-leaflet", () => ({
  MapContainer: ({ children }: { children: unknown }) => (
    <div data-testid="leaflet-map">{children as React.ReactNode}</div>
  ),
  TileLayer: ({ attribution }: { attribution?: string }) => (
    <div data-testid="leaflet-tile-layer" data-attribution={attribution} />
  ),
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

function installBlockedApiMocks() {
  return vi.spyOn(apiClient, "get").mockImplementation(async (url: string) => {
    if (url === "/") return { data: TEST_FIXTURE_ROOT };
    if (url === "/api/health") return { data: TEST_FIXTURE_HEALTH };
    if (url === "/api/analytics/status") return { data: TEST_FIXTURE_BLOCKED_STATUS };
    if (url === "/api/cooling/status") return { data: TEST_FIXTURE_BLOCKED_STATUS };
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
      <DashboardProvider>
        <AppRoutes />
      </DashboardProvider>
    </MemoryRouter>
  );
}

describe("Urban Heat Intelligence Phase 7 Dashboard", () => {
  beforeEach(() => {
    vi.restoreAllMocks();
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
      expect(screen.getByText(/Backend Service Health/i)).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("link", { name: "Vegetation Analysis" }));
    await waitFor(() => {
      expect(
        screen.getByText(/NDVI & vegetation observations unavailable/i)
      ).toBeInTheDocument();
    });
  });

  it("keeps HeatMap in honest empty state when spatial prerequisites are blocked, and mounts Leaflet only when ready", async () => {
    installBlockedApiMocks();
    renderAtRoute("/heat-map");

    await waitFor(() => {
      expect(
        screen.getByText(/Verified spatial boundary & map layers unavailable/i)
      ).toBeInTheDocument();
    });
    expect(screen.queryByTestId("leaflet-map")).not.toBeInTheDocument();

    vi.restoreAllMocks();
    vi.spyOn(apiClient, "get").mockImplementation(async (url: string) => {
      if (url === "/") return { data: TEST_FIXTURE_ROOT };
      if (url === "/api/health") return { data: TEST_FIXTURE_HEALTH };
      if (url === "/api/analytics/status") {
        return {
          data: {
            ...TEST_FIXTURE_BLOCKED_STATUS,
            status: "ready",
            ready: true,
            blockers: [],
            inequality_available: true,
          },
        };
      }
      return { data: TEST_FIXTURE_BLOCKED_STATUS };
    });

    renderAtRoute("/heat-map");
    await waitFor(() => {
      expect(screen.getByTestId("leaflet-map")).toBeInTheDocument();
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
});
