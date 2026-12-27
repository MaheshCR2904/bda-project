import {
  Activity,
  BarChart3,
  Clock,
  Database,
  Flame,
  LayoutDashboard,
  Map,
  Scale,
  Settings,
  SlidersHorizontal,
  Trees,
  Users,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";

export interface NavItem {
  path: string;
  label: string;
  shortTitle: string;
  icon: LucideIcon;
}

export const NAV_ITEMS: NavItem[] = [
  { path: "/", label: "Overview", shortTitle: "Dashboard Overview", icon: LayoutDashboard },
  { path: "/heat-map", label: "Heat Map", shortTitle: "Geospatial Heat Map", icon: Map },
  {
    path: "/vegetation",
    label: "Vegetation Analysis",
    shortTitle: "NDVI & Vegetation Analysis",
    icon: Trees,
  },
  {
    path: "/exposure",
    label: "Population Exposure",
    shortTitle: "Population Heat Exposure",
    icon: Users,
  },
  {
    path: "/inequality",
    label: "Heat Inequality",
    shortTitle: "Heat Inequality Index (HII v1.0)",
    icon: Scale,
  },
  {
    path: "/cooling-priority",
    label: "Cooling Priority",
    shortTitle: "Cooling Priority & Interventions",
    icon: Flame,
  },
  {
    path: "/temporal",
    label: "Temporal Analysis",
    shortTitle: "Temporal & Cross-Sensor Trends",
    icon: Clock,
  },
  {
    path: "/data-sources",
    label: "Data Sources",
    shortTitle: "Ingestion & Provenance",
    icon: Database,
  },
  {
    path: "/system-status",
    label: "System Status",
    shortTitle: "System & Pipeline Diagnostics",
    icon: Activity,
  },
  {
    path: "/settings",
    label: "Settings",
    shortTitle: "Platform Configuration",
    icon: Settings,
  },
];

export const ROUTE_TITLES: Record<string, string> = {
  "/login": "Account Sign In",
  "/register": "Create Account",
  "/profile": "User Profile & Security",
  "/admin": "Administration & Audit Console",
};

export { BarChart3, SlidersHorizontal };
