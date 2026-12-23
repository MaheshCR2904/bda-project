# Frontend Dashboard — Urban Heat Intelligence (Phase 7)

Interactive GIS and environmental analytics frontend built with **React**, **Vite**, **TypeScript**, **Tailwind CSS**, **React Router**, **Leaflet**, **Plotly.js**, **Axios**, **Framer Motion**, and **Lucide React**.

The frontend connects exclusively to the existing Phase 1–6 **FastAPI** backend (`http://127.0.0.1:8000`) and enforces all scientific and real-data safeguards: missing or blocked datasets render `"Data unavailable"` or `"Real data unavailable"` alongside exact backend blockers rather than fabricated values or zero placeholders.

---

## 1. Architecture & Directory Layout

```text
frontend/
├── .env.example                    # Safe environment configuration (VITE_API_BASE_URL)
├── .gitignore
├── index.html
├── package.json
├── postcss.config.js
├── tailwind.config.ts
├── tsconfig.json
├── vite.config.ts
└── src/
    ├── api/                        # Typed Axios client + endpoint modules
    │   ├── client.ts               # Base URL, timeout, normalized errors, 502/503/504 retry
    │   ├── health.ts               # GET / and GET /api/health
    │   ├── ingestion.ts            # GET /api/ingestion/{sources,datasets,report}
    │   ├── analytics.ts            # GET /api/analytics/{status,exposure,inequality}
    │   └── cooling.ts              # GET /api/cooling/{status,priority,summary,recommendations,zones/{id}}
    ├── components/
    │   ├── cards/KpiCard.tsx
    │   ├── charts/PlotlyChart.tsx
    │   ├── common/                 # EmptyBlockedState, LoadingSkeleton, StatusBadge
    │   ├── layout/AppShell.tsx
    │   └── navigation/             # Collapsible Sidebar + responsive TopBar
    ├── hooks/
    │   ├── useApiQuery.ts          # Cancellation-safe fetching hook
    │   └── useDashboardContext.tsx # Shared city selector, refresh & gate state
    ├── pages/
    │   ├── Overview/OverviewPage.tsx
    │   ├── HeatMap/HeatMapPage.tsx
    │   ├── Vegetation/VegetationPage.tsx
    │   ├── PopulationExposure/PopulationExposurePage.tsx
    │   ├── HeatInequality/HeatInequalityPage.tsx
    │   ├── CoolingPriority/CoolingPriorityPage.tsx
    │   ├── TemporalAnalysis/TemporalAnalysisPage.tsx
    │   ├── DataSources/DataSourcesPage.tsx
    │   ├── SystemStatus/SystemStatusPage.tsx
    │   └── Settings/SettingsPage.tsx
    ├── routes/navigation.ts
    ├── styles/
    │   ├── tokens.css              # Dark GIS design tokens
    │   └── index.css
    ├── test/
    │   ├── setup.ts
    │   └── Dashboard.test.tsx      # Vitest + React Testing Library suite (TEST_FIXTURE_ONLY mocks)
    ├── types/api.ts                # TypeScript interfaces matching FastAPI schemas
    └── utils/formatters.ts         # Safe null/NaN formatting ("Data unavailable")
```

---

## 2. Dashboard Pages & FastAPI Integration

| Route | Page | Backend Endpoints Used | Scientific & Empty-State Rules |
| :--- | :--- | :--- | :--- |
| `/` | Overview | `/`, `/api/health`, `/api/ingestion/report`, `/api/analytics/*`, `/api/cooling/*` | Displays KPI cards with `"Data unavailable"` when blocked; renders Plotly distributions only when real results exist. |
| `/heat-map` | Interactive Heat Map | `/api/analytics/status`, `/api/cooling/status` | Keeps Landsat (30m) and MODIS (1000m) separate; never renders ERA5 air temperature as LST; shows empty map state until verified geometry exists. |
| `/vegetation` | Vegetation Analysis | `/api/analytics/inequality`, `/api/analytics/status` | Displays `NDVI = (NIR - Red) / (NIR + Red)` reflectance basis; shows unavailable state until validated SR/NDVI outputs exist. |
| `/exposure` | Population Exposure | `/api/analytics/exposure` | Displays population-weighted vs. unweighted LST, exposure delta, bands, and excluded zones; distinguishes population vs. density vs. exposure. |
| `/inequality` | Heat Inequality | `/api/analytics/inequality` | Consumes backend Phase 5 `HII v1.0` scores, weights, and completeness without client-side recalculation. |
| `/cooling-priority` | Cooling Priority | `/api/cooling/priority`, `/priority/summary`, `/recommendations`, `/zones/{id}` | Supports category/zone/intervention filters, pagination, zone detail modal/panel, and retains official-standard & feasibility disclaimers. |
| `/temporal` | Temporal Analysis | `/api/analytics/status`, `/api/ingestion/datasets` | Enforces date-range inspection without client-side interpolation or fabricated historical series. |
| `/data-sources` | Data Sources | `/api/ingestion/sources`, `/api/ingestion/datasets`, `/api/ingestion/report` | Lists Landsat, MODIS, ERA5, WorldPop, OpenStreetMap provenance, checksums, and readiness blockers. |
| `/system-status` | System Status | `/`, `/api/health`, `/api/analytics/status`, `/api/cooling/status` | Reports real API health, geospatial dependency checks, and gate state; never infers HDFS/Spark availability solely from HTTP 200. |
| `/settings` | Settings | `/api/health`, `/api/analytics/status` | Read-only display of API base URL, active city, and methodology safety policies. |

---

## 3. Environment Configuration

Copy `.env.example` to `.env` if you need to override the backend address:

```env
VITE_API_BASE_URL=http://127.0.0.1:8000
```

---

## 4. Installation, Startup & Testing

Start the FastAPI backend first from the repository root:

```powershell
cd "d:\SEM3\bda project\urban-heat-intelligence"
python run.py
```

Then install dependencies and launch the React + Vite frontend:

```powershell
cd "d:\SEM3\bda project\urban-heat-intelligence\frontend"
npm install
npm run dev
```

Local development URLs:
- **Frontend:** `http://localhost:5173` (or `http://127.0.0.1:5173`)
- **Backend API:** `http://127.0.0.1:8000` (OpenAPI docs at `http://127.0.0.1:8000/docs`)

Run frontend tests and production build:

```powershell
npm test
npm run build
```

---

## 5. Real-Data Limitations & Known Issues

- **Real-data status:** Verified Bengaluru boundaries/bounding boxes, provider credentials (`.env`), and validated Phase 2 satellite/population datasets are not yet populated, so analytical and map layers intentionally render honest `"Real data unavailable"` / `"blocked"` states.
- **Map & Chart Availability:** Leaflet map containers and Plotly charts mount only when validated backend spatial/analytical outputs exist; automated tests verify both states using isolated `TEST_FIXTURE_ONLY` mocked API responses.
