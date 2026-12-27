import { ShieldAlert } from "lucide-react";
import type { ReactNode } from "react";
import { Link, Navigate, useLocation } from "react-router-dom";
import { LoadingSkeleton } from "../common/LoadingSkeleton";
import { useAuth } from "../../hooks/useAuth";
import type { UserRole } from "../../types/api";

interface ProtectedRouteProps {
  children: ReactNode;
  allowedRoles?: UserRole[];
}

export function ProtectedRoute({ children, allowedRoles }: ProtectedRouteProps) {
  const { user, initializing, isAuthenticated } = useAuth();
  const location = useLocation();

  if (initializing) {
    return <LoadingSkeleton cards={3} />;
  }

  if (!isAuthenticated || !user) {
    return <Navigate to="/login" state={{ from: location.pathname }} replace />;
  }

  if (allowedRoles && !allowedRoles.includes(user.role)) {
    return (
      <section className="mx-auto max-w-2xl rounded-xl border border-rose-500/40 bg-gis-panel/90 p-6 shadow-panel">
        <div className="flex items-start gap-3">
          <div className="rounded-lg border border-rose-500/40 bg-rose-500/15 p-2.5 text-rose-300">
            <ShieldAlert className="h-5 w-5" aria-hidden="true" />
          </div>
          <div>
            <h2 className="text-base font-semibold text-gis-text">403 — Access Forbidden</h2>
            <p className="mt-1 text-xs text-gis-muted">
              Your account role (<code className="font-mono text-gis-accent">{user.role}</code>)
              does not have permission to view this resource. Required role:{" "}
              <code className="font-mono text-gis-text">{allowedRoles.join(", ")}</code>.
            </p>
            <div className="mt-4 flex gap-3">
              <Link
                to="/"
                className="rounded-lg border border-gis-border bg-gis-elevated px-3 py-1.5 text-xs font-medium text-gis-text hover:border-gis-accent"
              >
                Return to Overview
              </Link>
              <Link
                to="/profile"
                className="rounded-lg border border-gis-accent/40 bg-gis-accent/15 px-3 py-1.5 text-xs font-medium text-gis-accent"
              >
                View My Profile
              </Link>
            </div>
          </div>
        </div>
      </section>
    );
  }

  return <>{children}</>;
}
