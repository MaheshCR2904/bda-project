import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import {
  fetchMyProfile,
  loginAccount,
  logoutAccount,
  refreshAuthSession,
  registerAccount,
  updateMyProfile,
} from "../api/auth";
import { clearAuthSessionTokens, setSessionExpiredListener } from "../api/client";
import type { UserProfile, UserRole } from "../types/api";

interface AuthContextValue {
  user: UserProfile | null;
  initializing: boolean;
  isAuthenticated: boolean;
  hasRole: (...roles: UserRole[]) => boolean;
  login: (email: string, password: string) => Promise<UserProfile>;
  register: (payload: {
    full_name: string;
    email: string;
    password: string;
    organization?: string;
    job_title?: string;
  }) => Promise<UserProfile>;
  logout: () => Promise<void>;
  refreshProfile: () => Promise<UserProfile | null>;
  updateProfile: (payload: {
    full_name?: string;
    organization?: string | null;
    job_title?: string | null;
  }) => Promise<UserProfile>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

function hasCsrfSessionHint(): boolean {
  if (typeof document === "undefined" || !document.cookie) return false;
  return document.cookie.split(";").some((p) => p.trim().startsWith("uhi_csrf_token="));
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<UserProfile | null>(null);
  const [initializing, setInitializing] = useState<boolean>(true);

  useEffect(() => {
    setSessionExpiredListener(() => {
      setUser(null);
    });
    return () => setSessionExpiredListener(null);
  }, []);

  useEffect(() => {
    let active = true;
    // Restore session using HttpOnly refresh cookie when a CSRF session cookie exists.
    if (!hasCsrfSessionHint()) {
      setInitializing(false);
      return;
    }

    refreshAuthSession()
      .then((res) => {
        if (!active) return;
        setUser(res?.user ?? null);
      })
      .finally(() => {
        if (active) setInitializing(false);
      });

    return () => {
      active = false;
    };
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    const res = await loginAccount({ email, password });
    setUser(res.user);
    return res.user;
  }, []);

  const register = useCallback(
    async (payload: {
      full_name: string;
      email: string;
      password: string;
      organization?: string;
      job_title?: string;
    }) => {
      const res = await registerAccount(payload);
      setUser(res.user);
      return res.user;
    },
    []
  );

  const logout = useCallback(async () => {
    try {
      await logoutAccount();
    } finally {
      clearAuthSessionTokens();
      setUser(null);
    }
  }, []);

  const refreshProfile = useCallback(async () => {
    try {
      const profile = await fetchMyProfile();
      setUser(profile);
      return profile;
    } catch {
      return null;
    }
  }, []);

  const updateProfile = useCallback(
    async (payload: {
      full_name?: string;
      organization?: string | null;
      job_title?: string | null;
    }) => {
      const updated = await updateMyProfile(payload);
      setUser(updated);
      return updated;
    },
    []
  );

  const hasRole = useCallback(
    (...roles: UserRole[]) => Boolean(user && roles.includes(user.role)),
    [user]
  );

  return (
    <AuthContext.Provider
      value={{
        user,
        initializing,
        isAuthenticated: Boolean(user),
        hasRole,
        login,
        register,
        logout,
        refreshProfile,
        updateProfile,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used within an AuthProvider.");
  }
  return ctx;
}
