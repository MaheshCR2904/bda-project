import { KeyRound, UserCheck } from "lucide-react";
import { useState, type FormEvent } from "react";
import { useNavigate } from "react-router-dom";
import { changeMyPassword } from "../../api/auth";
import { normalizeApiError } from "../../api/client";
import { StatusBadge } from "../../components/common/StatusBadge";
import { useAuth } from "../../hooks/useAuth";
import { formatUtcTimestamp } from "../../utils/formatters";

export function ProfilePage() {
  const { user, updateProfile, logout } = useAuth();
  const navigate = useNavigate();

  const [fullName, setFullName] = useState(user?.full_name ?? "");
  const [organization, setOrganization] = useState(user?.organization ?? "");
  const [jobTitle, setJobTitle] = useState(user?.job_title ?? "");
  const [profileStatus, setProfileStatus] = useState<{
    type: "ok" | "error";
    text: string;
  } | null>(null);
  const [savingProfile, setSavingProfile] = useState(false);

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmNewPassword, setConfirmNewPassword] = useState("");
  const [pwStatus, setPwStatus] = useState<{ type: "ok" | "error"; text: string } | null>(
    null
  );
  const [savingPw, setSavingPw] = useState(false);

  if (!user) return null;

  const handleSaveProfile = async (e: FormEvent) => {
    e.preventDefault();
    setProfileStatus(null);
    if (fullName.trim().length < 2) {
      setProfileStatus({ type: "error", text: "Full name must be at least 2 characters." });
      return;
    }
    setSavingProfile(true);
    try {
      await updateProfile({
        full_name: fullName.trim(),
        organization: organization.trim() || null,
        job_title: jobTitle.trim() || null,
      });
      setProfileStatus({ type: "ok", text: "Profile details saved cleanly." });
    } catch (err) {
      setProfileStatus({ type: "error", text: normalizeApiError(err).message });
    } finally {
      setSavingProfile(false);
    }
  };

  const handleChangePassword = async (e: FormEvent) => {
    e.preventDefault();
    setPwStatus(null);
    if (newPassword !== confirmNewPassword) {
      setPwStatus({ type: "error", text: "New passwords do not match." });
      return;
    }
    setSavingPw(true);
    try {
      const res = await changeMyPassword({
        current_password: currentPassword,
        new_password: newPassword,
      });
      setPwStatus({ type: "ok", text: res.message });
      setCurrentPassword("");
      setNewPassword("");
      setConfirmNewPassword("");
      await logout();
      navigate("/login", { replace: true });
    } catch (err) {
      setPwStatus({ type: "error", text: normalizeApiError(err).message });
    } finally {
      setSavingPw(false);
    }
  };

  return (
    <div className="space-y-6">
      <section className="rounded-xl border border-gis-border bg-gis-panel/90 p-5 shadow-panel">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <UserCheck className="h-5 w-5 text-gis-accent" aria-hidden="true" />
            <div>
              <h2 className="text-sm font-semibold text-gis-text">User Account &amp; Profile</h2>
              <p className="text-xs text-gis-muted">
                Email and assigned role are read-only for security; contact an Admin for role updates.
              </p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <StatusBadge status="ok" label={user.role} />
            <StatusBadge
              status={user.account_status === "active" ? "validated" : "failed"}
              label={user.account_status}
            />
          </div>
        </div>

        <dl className="mt-4 grid grid-cols-1 gap-3 text-xs sm:grid-cols-3">
          <div className="rounded-lg border border-gis-border bg-gis-surface/80 p-3">
            <dt className="text-gis-muted">Email Address</dt>
            <dd className="mt-1 font-mono text-gis-text">{user.email}</dd>
          </div>
          <div className="rounded-lg border border-gis-border bg-gis-surface/80 p-3">
            <dt className="text-gis-muted">Assigned Role</dt>
            <dd className="mt-1 font-mono text-gis-accent">{user.role}</dd>
          </div>
          <div className="rounded-lg border border-gis-border bg-gis-surface/80 p-3">
            <dt className="text-gis-muted">Created At</dt>
            <dd className="mt-1 font-mono text-[11px] text-gis-text">
              {formatUtcTimestamp(user.created_at)}
            </dd>
          </div>
        </dl>

        {profileStatus && (
          <div
            role="status"
            className={`mt-4 rounded-lg border px-3 py-2 text-xs ${
              profileStatus.type === "ok"
                ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-200"
                : "border-rose-500/40 bg-rose-500/10 text-rose-200"
            }`}
          >
            {profileStatus.text}
          </div>
        )}

        <form onSubmit={handleSaveProfile} className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
          <label className="text-xs text-gis-muted">
            Full Name
            <input
              type="text"
              required
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              className="mt-1 w-full rounded-lg border border-gis-border bg-gis-surface px-3 py-2 text-xs text-gis-text focus:border-gis-accent focus:outline-none"
            />
          </label>
          <label className="text-xs text-gis-muted">
            Organization
            <input
              type="text"
              value={organization}
              onChange={(e) => setOrganization(e.target.value)}
              className="mt-1 w-full rounded-lg border border-gis-border bg-gis-surface px-3 py-2 text-xs text-gis-text focus:border-gis-accent focus:outline-none"
            />
          </label>
          <label className="text-xs text-gis-muted">
            Title / Affiliation
            <input
              type="text"
              value={jobTitle}
              onChange={(e) => setJobTitle(e.target.value)}
              className="mt-1 w-full rounded-lg border border-gis-border bg-gis-surface px-3 py-2 text-xs text-gis-text focus:border-gis-accent focus:outline-none"
            />
          </label>
          <div className="sm:col-span-3">
            <button
              type="submit"
              disabled={savingProfile}
              className="rounded-lg border border-gis-accent/50 bg-gis-accent/15 px-4 py-2 text-xs font-medium text-gis-accent hover:bg-gis-accent/25 disabled:opacity-50"
            >
              {savingProfile ? "Saving..." : "Update Profile"}
            </button>
          </div>
        </form>
      </section>

      <section className="rounded-xl border border-gis-border bg-gis-panel/90 p-5 shadow-panel">
        <div className="flex items-center gap-2">
          <KeyRound className="h-4 w-4 text-gis-accent" aria-hidden="true" />
          <h3 className="text-sm font-semibold text-gis-text">Change Password</h3>
        </div>
        <p className="mt-1 text-xs text-gis-muted">
          Updating your password immediately revokes active refresh sessions.
        </p>

        {pwStatus && (
          <div
            role="status"
            className={`mt-3 rounded-lg border px-3 py-2 text-xs ${
              pwStatus.type === "ok"
                ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-200"
                : "border-rose-500/40 bg-rose-500/10 text-rose-200"
            }`}
          >
            {pwStatus.text}
          </div>
        )}

        <form onSubmit={handleChangePassword} className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
          <label className="text-xs text-gis-muted">
            Current Password
            <input
              type="password"
              required
              autoComplete="current-password"
              value={currentPassword}
              onChange={(e) => setCurrentPassword(e.target.value)}
              className="mt-1 w-full rounded-lg border border-gis-border bg-gis-surface px-3 py-2 text-xs text-gis-text focus:border-gis-accent focus:outline-none"
            />
          </label>
          <label className="text-xs text-gis-muted">
            New Password
            <input
              type="password"
              required
              autoComplete="new-password"
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              className="mt-1 w-full rounded-lg border border-gis-border bg-gis-surface px-3 py-2 text-xs text-gis-text focus:border-gis-accent focus:outline-none"
            />
          </label>
          <label className="text-xs text-gis-muted">
            Confirm New Password
            <input
              type="password"
              required
              autoComplete="new-password"
              value={confirmNewPassword}
              onChange={(e) => setConfirmNewPassword(e.target.value)}
              className="mt-1 w-full rounded-lg border border-gis-border bg-gis-surface px-3 py-2 text-xs text-gis-text focus:border-gis-accent focus:outline-none"
            />
          </label>
          <div className="sm:col-span-3">
            <button
              type="submit"
              disabled={savingPw}
              className="rounded-lg border border-amber-500/40 bg-amber-500/15 px-4 py-2 text-xs font-medium text-amber-200 hover:bg-amber-500/25 disabled:opacity-50"
            >
              {savingPw ? "Updating Password..." : "Change Password"}
            </button>
          </div>
        </form>
      </section>
    </div>
  );
}
