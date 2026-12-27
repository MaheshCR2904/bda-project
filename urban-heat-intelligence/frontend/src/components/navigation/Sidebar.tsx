import { ChevronLeft, ChevronRight, Globe2, LogIn, LogOut, Shield, UserCheck, UserPlus, X } from "lucide-react";
import { NavLink } from "react-router-dom";
import { useAuth } from "../../hooks/useAuth";
import { NAV_ITEMS } from "../../routes/navigation";

interface SidebarProps {
  collapsed: boolean;
  onToggleCollapse: () => void;
  mobileOpen: boolean;
  onCloseMobile: () => void;
}

export function Sidebar({
  collapsed,
  onToggleCollapse,
  mobileOpen,
  onCloseMobile,
}: SidebarProps) {
  const { user, isAuthenticated, logout } = useAuth();

  const renderNavLinks = (isMobile: boolean) => (
    <nav className="flex-1 space-y-1 overflow-y-auto px-2.5 py-4" aria-label="Primary">
      {NAV_ITEMS.map((item) => {
        const Icon = item.icon;
        return (
          <NavLink
            key={item.path}
            to={item.path}
            end={item.path === "/"}
            onClick={isMobile ? onCloseMobile : undefined}
            className={({ isActive }) =>
              `flex items-center gap-3 rounded-lg px-3 py-2 text-xs font-medium transition ${
                isActive
                  ? "border border-gis-accent/40 bg-gis-accent/15 text-gis-accent"
                  : "border border-transparent text-gis-muted hover:bg-gis-elevated/70 hover:text-gis-text"
              }`
            }
            title={collapsed && !isMobile ? item.label : undefined}
          >
            <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
            {(!collapsed || isMobile) && <span className="truncate">{item.label}</span>}
          </NavLink>
        );
      })}

      <div className="my-2 border-t border-gis-border pt-2">
        {isAuthenticated && user ? (
          <>
            <NavLink
              to="/profile"
              onClick={isMobile ? onCloseMobile : undefined}
              className={({ isActive }) =>
                `flex items-center gap-3 rounded-lg px-3 py-2 text-xs font-medium transition ${
                  isActive
                    ? "border border-gis-accent/40 bg-gis-accent/15 text-gis-accent"
                    : "border border-transparent text-gis-muted hover:bg-gis-elevated/70 hover:text-gis-text"
                }`
              }
              title={collapsed && !isMobile ? "Profile" : undefined}
            >
              <UserCheck className="h-4 w-4 shrink-0" aria-hidden="true" />
              {(!collapsed || isMobile) && <span className="truncate">Profile</span>}
            </NavLink>
            {user.role === "admin" && (
              <NavLink
                to="/admin"
                onClick={isMobile ? onCloseMobile : undefined}
                className={({ isActive }) =>
                  `flex items-center gap-3 rounded-lg px-3 py-2 text-xs font-medium transition ${
                    isActive
                      ? "border border-gis-accent/40 bg-gis-accent/15 text-gis-accent"
                      : "border border-transparent text-gis-muted hover:bg-gis-elevated/70 hover:text-gis-text"
                  }`
                }
                title={collapsed && !isMobile ? "Admin Console" : undefined}
              >
                <Shield className="h-4 w-4 shrink-0" aria-hidden="true" />
                {(!collapsed || isMobile) && <span className="truncate">Admin Console</span>}
              </NavLink>
            )}
            <button
              type="button"
              onClick={() => {
                logout();
                if (isMobile) onCloseMobile();
              }}
              className="flex w-full items-center gap-3 rounded-lg border border-transparent px-3 py-2 text-left text-xs font-medium text-gis-muted transition hover:bg-gis-elevated/70 hover:text-rose-300"
              title={collapsed && !isMobile ? "Logout" : undefined}
            >
              <LogOut className="h-4 w-4 shrink-0" aria-hidden="true" />
              {(!collapsed || isMobile) && <span className="truncate">Logout</span>}
            </button>
          </>
        ) : (
          <>
            <NavLink
              to="/login"
              onClick={isMobile ? onCloseMobile : undefined}
              className={({ isActive }) =>
                `flex items-center gap-3 rounded-lg px-3 py-2 text-xs font-medium transition ${
                  isActive
                    ? "border border-gis-accent/40 bg-gis-accent/15 text-gis-accent"
                    : "border border-transparent text-gis-muted hover:bg-gis-elevated/70 hover:text-gis-text"
                }`
              }
              title={collapsed && !isMobile ? "Login" : undefined}
            >
              <LogIn className="h-4 w-4 shrink-0" aria-hidden="true" />
              {(!collapsed || isMobile) && <span className="truncate">Login</span>}
            </NavLink>
            <NavLink
              to="/register"
              onClick={isMobile ? onCloseMobile : undefined}
              className={({ isActive }) =>
                `flex items-center gap-3 rounded-lg px-3 py-2 text-xs font-medium transition ${
                  isActive
                    ? "border border-gis-accent/40 bg-gis-accent/15 text-gis-accent"
                    : "border border-transparent text-gis-muted hover:bg-gis-elevated/70 hover:text-gis-text"
                }`
              }
              title={collapsed && !isMobile ? "Register" : undefined}
            >
              <UserPlus className="h-4 w-4 shrink-0" aria-hidden="true" />
              {(!collapsed || isMobile) && <span className="truncate">Register</span>}
            </NavLink>
          </>
        )}
      </div>
    </nav>
  );

  return (
    <>
      {/* Desktop collapsible sidebar */}
      <aside
        className={`hidden flex-col border-r border-gis-border bg-gis-surface/95 transition-all duration-200 lg:flex ${
          collapsed ? "w-16" : "w-60"
        }`}
      >
        <div className="flex h-14 items-center justify-between border-b border-gis-border px-3">
          <div className="flex items-center gap-2.5 overflow-hidden">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border border-gis-accent/40 bg-gis-accent/10 text-gis-accent">
              <Globe2 className="h-4 w-4" aria-hidden="true" />
            </div>
            {!collapsed && (
              <div className="min-w-0">
                <p className="truncate text-xs font-bold tracking-wide text-gis-text">
                  URBAN HEAT
                </p>
                <p className="truncate text-[10px] text-gis-subtle">
                  GIS Intelligence
                </p>
              </div>
            )}
          </div>
          <button
            type="button"
            onClick={onToggleCollapse}
            aria-label={collapsed ? "Expand sidebar" : "Collapse sidebar"}
            className="rounded p-1 text-gis-muted transition hover:bg-gis-elevated hover:text-gis-text"
          >
            {collapsed ? (
              <ChevronRight className="h-4 w-4" />
            ) : (
              <ChevronLeft className="h-4 w-4" />
            )}
          </button>
        </div>

        {renderNavLinks(false)}

        {!collapsed && (
          <div className="border-t border-gis-border p-3 text-[11px] text-gis-subtle">
            <p className="font-medium text-gis-muted">MCA Big Data Platform</p>
            <p>Phases 1–7 Architecture</p>
          </div>
        )}
      </aside>

      {/* Mobile navigation drawer */}
      {mobileOpen && (
        <div className="fixed inset-0 z-50 flex lg:hidden" role="dialog" aria-modal="true">
          <div
            className="fixed inset-0 bg-black/70"
            onClick={onCloseMobile}
            aria-hidden="true"
          />
          <aside className="relative z-10 flex w-64 flex-col border-r border-gis-border bg-gis-surface">
            <div className="flex h-14 items-center justify-between border-b border-gis-border px-4">
              <div className="flex items-center gap-2.5">
                <Globe2 className="h-4 w-4 text-gis-accent" aria-hidden="true" />
                <span className="text-xs font-bold tracking-wide text-gis-text">
                  URBAN HEAT GIS
                </span>
              </div>
              <button
                type="button"
                onClick={onCloseMobile}
                aria-label="Close navigation menu"
                className="rounded p-1 text-gis-muted hover:text-gis-text"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            {renderNavLinks(true)}
          </aside>
        </div>
      )}
    </>
  );
}
