import { UserPlus } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { normalizeApiError } from "../../api/client";
import { useAuth } from "../../hooks/useAuth";

export function RegisterPage() {
  const { register } = useAuth();
  const navigate = useNavigate();

  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [organization, setOrganization] = useState("");
  const [jobTitle, setJobTitle] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const validatePasswordClient = (pw: string): string | null => {
    if (pw.length < 8) return "Password must be at least 8 characters.";
    if (!/[A-Z]/.test(pw)) return "Password must contain at least one uppercase letter.";
    if (!/[a-z]/.test(pw)) return "Password must contain at least one lowercase letter.";
    if (!/\d/.test(pw)) return "Password must contain at least one digit.";
    if (!/[^A-Za-z0-9\s]/.test(pw)) {
      return "Password must contain at least one special character.";
    }
    return null;
  };

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    if (fullName.trim().length < 2) {
      setErrorMsg("Full name must be at least 2 characters.");
      return;
    }
    const pwErr = validatePasswordClient(password);
    if (pwErr) {
      setErrorMsg(pwErr);
      return;
    }
    if (password !== confirmPassword) {
      setErrorMsg("Passwords do not match.");
      return;
    }

    setSubmitting(true);
    try {
      await register({
        full_name: fullName.trim(),
        email: email.trim(),
        password,
        organization: organization.trim() || undefined,
        job_title: jobTitle.trim() || undefined,
      });
      navigate("/profile", { replace: true });
    } catch (err) {
      setErrorMsg(normalizeApiError(err).message);
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <section className="mx-auto max-w-md rounded-xl border border-gis-border bg-gis-panel/90 p-6 shadow-panel">
      <div className="flex items-center gap-2.5">
        <div className="rounded-lg border border-gis-accent/40 bg-gis-accent/10 p-2 text-gis-accent">
          <UserPlus className="h-5 w-5" aria-hidden="true" />
        </div>
        <div>
          <h2 className="text-base font-semibold text-gis-text">Create Account</h2>
          <p className="text-xs text-gis-muted">
            Public registration assigns the Standard User role cleanly
          </p>
        </div>
      </div>

      {errorMsg && (
        <div
          role="alert"
          className="mt-4 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-200"
        >
          {errorMsg}
        </div>
      )}

      <form onSubmit={handleSubmit} className="mt-5 space-y-3.5">
        <label className="block text-xs text-gis-muted">
          Full Name
          <input
            type="text"
            required
            value={fullName}
            onChange={(e) => setFullName(e.target.value)}
            placeholder="Arun Singh"
            className="mt-1 w-full rounded-lg border border-gis-border bg-gis-surface px-3 py-2 text-xs text-gis-text placeholder:text-gis-subtle focus:border-gis-accent focus:outline-none"
          />
        </label>

        <label className="block text-xs text-gis-muted">
          Email Address
          <input
            type="email"
            required
            autoComplete="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="researcher@example.edu"
            className="mt-1 w-full rounded-lg border border-gis-border bg-gis-surface px-3 py-2 text-xs text-gis-text placeholder:text-gis-subtle focus:border-gis-accent focus:outline-none"
          />
        </label>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <label className="block text-xs text-gis-muted">
            Organization (Optional)
            <input
              type="text"
              value={organization}
              onChange={(e) => setOrganization(e.target.value)}
              className="mt-1 w-full rounded-lg border border-gis-border bg-gis-surface px-3 py-2 text-xs text-gis-text focus:border-gis-accent focus:outline-none"
            />
          </label>
          <label className="block text-xs text-gis-muted">
            Role / Title (Optional)
            <input
              type="text"
              value={jobTitle}
              onChange={(e) => setJobTitle(e.target.value)}
              className="mt-1 w-full rounded-lg border border-gis-border bg-gis-surface px-3 py-2 text-xs text-gis-text focus:border-gis-accent focus:outline-none"
            />
          </label>
        </div>

        <label className="block text-xs text-gis-muted">
          Password (8+ chars, upper/lower/digit/special)
          <input
            type="password"
            required
            autoComplete="new-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className="mt-1 w-full rounded-lg border border-gis-border bg-gis-surface px-3 py-2 text-xs text-gis-text focus:border-gis-accent focus:outline-none"
          />
        </label>

        <label className="block text-xs text-gis-muted">
          Confirm Password
          <input
            type="password"
            required
            autoComplete="new-password"
            value={confirmPassword}
            onChange={(e) => setConfirmPassword(e.target.value)}
            className="mt-1 w-full rounded-lg border border-gis-border bg-gis-surface px-3 py-2 text-xs text-gis-text focus:border-gis-accent focus:outline-none"
          />
        </label>

        <button
          type="submit"
          disabled={submitting}
          className="w-full rounded-lg border border-gis-accent/50 bg-gis-accent/20 px-4 py-2 text-xs font-semibold text-gis-accent transition hover:bg-gis-accent/30 disabled:opacity-50"
        >
          {submitting ? "Creating Account..." : "Register"}
        </button>
      </form>

      <p className="mt-4 text-center text-xs text-gis-muted">
        Already registered?{" "}
        <Link to="/login" className="text-gis-accent hover:underline">
          Sign In
        </Link>
      </p>
    </section>
  );
}
