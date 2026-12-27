export interface RootResponse {
  project_name: string;
  short_name: string;
  version: string;
  phase: string;
  default_city: string;
  message: string;
}

export interface HealthResponse {
  status: string;
  project: string;
  environment: string;
  python_version: string;
  python_executable?: string;
  is_wsl?: boolean;
  configuration_status: string;
  default_city: string;
  config_files_present: {
    settings: boolean;
    cities: boolean;
  };
  timestamp_utc: string;
}

export interface GeoBoundaryFeatureCollection {
  type: "FeatureCollection";
  features: Array<{
    type: "Feature";
    properties: Record<string, unknown>;
    geometry: Record<string, unknown>;
  }>;
}

export interface GeoBoundaryResponse {
  city: string;
  boundary_id: string;
  dataset_name: string;
  geometry_type: string;
  crs: string;
  analysis_crs: string;
  feature_count: number;
  ward_id_field: string;
  bounding_box: {
    min_lon?: number | null;
    min_lat?: number | null;
    max_lon?: number | null;
    max_lat?: number | null;
    status?: string;
  };
  centroid: {
    lat?: number | null;
    lon?: number | null;
    status?: string;
  };
  validation_status: string;
  provenance: Record<string, unknown>;
  limitations: string[];
  geojson: GeoBoundaryFeatureCollection;
  cache_hit?: boolean;
}

export interface LayerAvailabilityItem {
  layer_id: string;
  label: string;
  resolution: string;
  domain: string;
  status: "available" | "partial" | "processing" | "unavailable" | "blocked" | "failed";
  blocker_category: "none" | "data" | "credentials" | "processing" | "configuration" | "dependency";
  reason: string;
  required_action: string;
}

export interface SystemStatusResponse {
  city: string;
  backend: {
    status: string;
    environment: string;
    python_executable: string;
    python_version: string;
    platform_system: string;
    platform_release: string;
    is_wsl: boolean;
    expected_wsl_venv: string;
    runtime_matches_intended_wsl: boolean;
  };
  geospatial: {
    core_libs_ready: boolean;
    dependencies: Record<string, boolean>;
  };
  infrastructure: {
    hdfs: {
      status: string;
      namenode_reachable: boolean;
      hdfs_cli_found: boolean;
      default_fs: string;
      message: string;
    };
    spark: {
      status: string;
      pyspark_available: boolean;
      pyspark_version: string | null;
      spark_home: string | null;
      master: string;
      expected_wsl_venv: string;
      message: string;
    };
    mongodb?: {
      configured: boolean;
      status: string;
      database_name?: string | null;
      error_category?: string | null;
      indexes_ready?: boolean;
      audit_retention_days?: number;
      audit_auto_expire_enabled?: boolean;
      message: string;
    };
  };
  boundary: {
    available: boolean;
    status: string;
    city: string;
    boundary_id?: string;
    dataset_name?: string;
    geometry_type?: string;
    crs: string | null;
    analysis_crs?: string;
    feature_count: number;
    ward_id_field?: string;
    validation_status?: string;
    limitations: string[];
    error?: string;
  };
  dataset_registry: {
    total_records: number;
    download_status_counts: Record<string, number>;
    validation_status_counts: Record<string, number>;
    validated_sources: string[];
    sources: IngestionSourceInfo[];
  };
  layer_availability: LayerAvailabilityItem[];
}

export interface IntegrityVerifyResponse {
  city: string;
  force_rehash: boolean;
  total_datasets: number;
  all_verified: boolean;
  datasets: Array<{
    dataset_name: string;
    dataset_source: string;
    validation_status: string;
    verified: boolean;
    cache_hit: boolean;
    rehashed: boolean;
    file_size_bytes?: number | null;
    expected_sha256?: string | null;
    computed_sha256?: string | null;
    reason?: string | null;
  }>;
}

export type UserRole = "standard_user" | "analyst" | "admin";

export interface UserProfile {
  id: string;
  full_name: string;
  email: string;
  role: UserRole;
  account_status: "active" | "deactivated";
  organization?: string | null;
  job_title?: string | null;
  dashboard_preferences?: Record<string, unknown>;
  created_at: string | null;
  updated_at?: string | null;
  last_login_at?: string | null;
}

export interface AuthTokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  csrf_token?: string;
  user: UserProfile;
}

export interface AdminUsersResponse {
  total: number;
  limit: number;
  offset: number;
  users: UserProfile[];
}

export interface AuditLogEvent {
  id: string;
  action: string;
  user_id: string | null;
  actor_role?: string | null;
  success: boolean;
  details: Record<string, unknown>;
  ip_address?: string | null;
  timestamp: string | null;
}

export interface AuditLogsResponse {
  total: number;
  limit: number;
  offset: number;
  events: AuditLogEvent[];
}

export interface IngestionSourceInfo {
  source_name: string;
  category: string;
  official_product: string;
  provider: string | null;
  enabled: boolean;
  requires_auth: boolean;
  auth_env_vars: string[];
  credentials_configured: boolean;
  requires_verified_bbox: boolean;
  ready_for_city: boolean;
  blockers: string[];
  spatial_resolution: string | null;
  temporal_resolution: string | null;
  license_attribution: string | null;
}

export interface IngestionSourcesResponse {
  city: string;
  sources: IngestionSourceInfo[];
}

export interface DatasetMetadataRecord {
  dataset_name: string;
  dataset_source: string;
  dataset_category: string;
  product_identifier: string | null;
  city: string;
  observation_date: string | null;
  requested_date_range: {
    start_date: string | null;
    end_date: string | null;
  };
  download_timestamp: string;
  source_url: string | null;
  local_file_path: string | null;
  file_format: string | null;
  file_size_bytes: number | null;
  sha256_checksum: string | null;
  spatial_resolution: string | null;
  temporal_resolution: string | null;
  coordinate_reference_system: string | null;
  processing_level: string | null;
  dataset_version: string | null;
  download_status: "downloaded" | "skipped" | "failed" | "unavailable" | "dry_run";
  validation_status: "validated" | "failed" | "skipped" | "unavailable" | "not_run";
  error_message: string | null;
  license_attribution: string | null;
  extra: Record<string, unknown>;
}

export interface IngestionDatasetsResponse {
  count: number;
  filters: {
    source: string | null;
    city: string | null;
  };
  datasets: DatasetMetadataRecord[];
}

export interface IngestionReportResponse {
  generated_at_utc: string;
  city_filter: string | null;
  total_records: number;
  download_status_counts: Record<string, number>;
  validation_status_counts: Record<string, number>;
  sources_summary: Record<string, Record<string, number>>;
  datasets: DatasetMetadataRecord[];
}

export interface AnalyticsStatusResponse {
  city: string;
  status: "ready" | "blocked" | "unavailable";
  ready: boolean;
  blockers: string[];
  recommendations: string[];
  validated_sources: string[];
  dependency_status: Record<string, boolean>;
  exposure_available: boolean;
  inequality_available: boolean;
}

export interface CompletenessInfo {
  total_zones: number;
  valid_zones: number;
  excluded_zones: number;
  completeness_ratio: number;
  completeness_percentage?: number;
  min_required_completeness_ratio: number;
  min_required_valid_zones?: number;
}

export interface TemperatureBandSummary {
  band: string;
  zone_count: number;
  population_sum: number;
  population_share_pct: number;
}

export interface ExcludedZoneDetail {
  zone_id: string;
  exclusion_reasons: string[];
  hii_score?: null;
  hii_status?: string;
  cooling_priority_score?: null;
  priority_rank?: null;
}

export interface ExposureReport {
  status: string;
  computed_at_utc: string;
  lst_sensor: string;
  lst_column: string;
  population_column: string;
  reason?: string;
  completeness: CompletenessInfo;
  population_weighted_lst_c: number | null;
  unweighted_mean_lst_c: number | null;
  exposure_delta_c: number | null;
  total_exposed_population: number | null;
  temperature_bands: TemperatureBandSummary[];
  excluded_zones_detail: ExcludedZoneDetail[];
}

export interface ExposureResponse {
  city: string;
  status: string;
  results_available: boolean;
  blockers?: string[];
  recommendations?: string[];
  report: ExposureReport | null;
}

export interface HIIZoneRecord {
  zone_id: string;
  lst_c?: number;
  population_sum?: number;
  population_exposure_metric?: number;
  ndvi_mean?: number;
  built_up_raw?: number;
  hii_score: number | null;
  hii_tier: string;
  hii_status: string;
  exclusion_reasons: string[];
}

export interface InequalityReport {
  status: string;
  computed_at_utc: string;
  lst_sensor: string;
  reason?: string;
  completeness: CompletenessInfo;
  methodology: {
    name: string;
    formula?: string;
    normalization: string;
    population_metric_basis?: string;
    built_up_source?: string;
    configured_weights: Record<string, number>;
    effective_weights?: Record<string, number>;
    limitations: string[];
  };
  summary: {
    mean_hii_score: number;
    median_hii_score: number;
    min_hii_score: number;
    max_hii_score: number;
    std_hii_score: number;
    tier_counts: Record<string, number>;
    zero_variance_components: string[];
  } | null;
  zones: HIIZoneRecord[];
  excluded_zones_detail: ExcludedZoneDetail[];
}

export interface InequalityResponse {
  city: string;
  status: string;
  results_available: boolean;
  blockers?: string[];
  recommendations?: string[];
  report: InequalityReport | null;
}

export interface CoolingStatusResponse {
  city: string;
  status: "ready" | "blocked" | "unavailable";
  ready: boolean;
  blockers: string[];
  recommendations: string[];
  validated_sources: string[];
  dependency_status: Record<string, boolean>;
  priority_available: boolean;
  recommendations_available: boolean;
}

export interface CoolingZoneRecord {
  zone_id: string;
  lst_c?: number;
  population_sum?: number;
  population_exposure_metric?: number;
  ndvi_mean?: number;
  built_up_ratio?: number;
  hii_score?: number;
  cooling_priority_score: number | null;
  priority_rank: number | null;
  priority_category: string | null;
  status: string;
  exclusion_reasons: string[];
  norm_heat_hazard?: number;
  norm_population_exposure?: number;
  norm_vegetation_deficit?: number;
  norm_built_up_burden?: number;
  norm_heat_inequality?: number;
}

export interface CoolingPriorityResponse {
  city: string;
  status: string;
  results_available: boolean;
  results: CoolingZoneRecord[];
  report?: null;
  blockers?: string[];
  recommendations?: string[];
  total_matching?: number;
  limit?: number;
  offset?: number;
  completeness?: CompletenessInfo;
  methodology?: {
    name: string;
    methodology_version: string;
    formula: string;
    scale: string;
    normalization_method: string;
    weights: Record<string, number>;
    classification_thresholds: Record<string, number>;
    official_standard: boolean;
    limitations: string[];
  };
}

export interface CoolingSummaryResponse {
  city: string;
  status: string;
  results_available: boolean;
  summary?: {
    eligible_zones_ranked: number;
    excluded_zones_count: number;
    mean_cps: number;
    median_cps: number;
    min_cps: number;
    max_cps: number;
    category_counts: Record<string, number>;
    zero_variance_components: string[];
    top_priority_zone_id: string;
  };
  completeness?: CompletenessInfo;
  sensitivity_analysis?: {
    status: string;
    note?: string;
    scenarios: Record<
      string,
      {
        weights: Record<string, number>;
        spearman_rank_correlation: number | null;
        top_k_overlap_count: number;
        top_k: number;
      }
    >;
  };
  provenance?: Record<string, unknown>;
  excluded_zones_count?: number;
  results?: never[];
  report?: null;
  blockers?: string[];
  recommendations?: string[];
}

export interface CoolingRecommendationItem {
  zone_id: string;
  priority_rank: number;
  priority_category: string;
  cooling_priority_score: number;
  intervention_type: string;
  intervention_label: string;
  justification: string;
  supporting_indicators: Record<string, number | null>;
  limitations: string;
  recommendation_status: string;
}

export interface CoolingRecommendationsResponse {
  city: string;
  status: string;
  results_available: boolean;
  methodology_note?: string;
  total_matching?: number;
  results: CoolingRecommendationItem[];
  report?: null;
  blockers?: string[];
  recommendations?: string[];
}

export interface CoolingZoneDetailResponse {
  city: string;
  zone_id: string;
  status: string;
  results_available: boolean;
  zone?: CoolingZoneRecord;
  recommendations: CoolingRecommendationItem[];
  results?: never[];
  report?: null;
  blockers?: string[];
}
