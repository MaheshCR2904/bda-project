import { apiClient, clearAuthSessionTokens, setAuthSessionTokens } from "./client";
import type {
  AdminUsersResponse,
  AuditLogsResponse,
  AuthTokenResponse,
  UserProfile,
  UserRole,
} from "../types/api";

export async function registerAccount(payload: {
  full_name: string;
  email: string;
  password: string;
  organization?: string;
  job_title?: string;
}): Promise<AuthTokenResponse> {
  const resp = await apiClient.post<AuthTokenResponse>("/api/auth/register", payload);
  setAuthSessionTokens(resp.data.access_token, resp.data.csrf_token);
  return resp.data;
}

export async function loginAccount(payload: {
  email: string;
  password: string;
}): Promise<AuthTokenResponse> {
  const resp = await apiClient.post<AuthTokenResponse>("/api/auth/login", payload);
  setAuthSessionTokens(resp.data.access_token, resp.data.csrf_token);
  return resp.data;
}

export async function refreshAuthSession(): Promise<AuthTokenResponse | null> {
  try {
    const resp = await apiClient.post<AuthTokenResponse>("/api/auth/refresh");
    setAuthSessionTokens(resp.data.access_token, resp.data.csrf_token);
    return resp.data;
  } catch {
    clearAuthSessionTokens();
    return null;
  }
}

export async function logoutAccount(): Promise<void> {
  try {
    await apiClient.post("/api/auth/logout");
  } finally {
    clearAuthSessionTokens();
  }
}

export async function fetchMyProfile(): Promise<UserProfile> {
  const resp = await apiClient.get<{ user: UserProfile }>("/api/auth/me");
  return resp.data.user;
}

export async function updateMyProfile(payload: {
  full_name?: string;
  organization?: string | null;
  job_title?: string | null;
  dashboard_preferences?: Record<string, unknown>;
}): Promise<UserProfile> {
  const resp = await apiClient.patch<{ user: UserProfile }>("/api/auth/me", payload);
  return resp.data.user;
}

export async function changeMyPassword(payload: {
  current_password: string;
  new_password: string;
}): Promise<{ status: string; message: string }> {
  const resp = await apiClient.post<{ status: string; message: string }>(
    "/api/auth/change-password",
    payload
  );
  clearAuthSessionTokens();
  return resp.data;
}

export async function adminListUsers(params?: {
  role?: string;
  account_status?: string;
  limit?: number;
  offset?: number;
}): Promise<AdminUsersResponse> {
  const resp = await apiClient.get<AdminUsersResponse>("/api/admin/users", { params });
  return resp.data;
}

export async function adminUpdateUserRole(
  userId: string,
  role: UserRole
): Promise<UserProfile> {
  const resp = await apiClient.patch<{ user: UserProfile }>(
    `/api/admin/users/${encodeURIComponent(userId)}/role`,
    { role }
  );
  return resp.data.user;
}

export async function adminUpdateUserStatus(
  userId: string,
  account_status: "active" | "deactivated"
): Promise<UserProfile> {
  const resp = await apiClient.patch<{ user: UserProfile }>(
    `/api/admin/users/${encodeURIComponent(userId)}/status`,
    { account_status }
  );
  return resp.data.user;
}

export async function adminListAuditLogs(params?: {
  action?: string;
  user_id?: string;
  limit?: number;
  offset?: number;
}): Promise<AuditLogsResponse> {
  const resp = await apiClient.get<AuditLogsResponse>("/api/admin/audit-logs", { params });
  return resp.data;
}
