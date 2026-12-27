import { LogIn } from "lucide-react";
import { useState, type FormEvent } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { normalizeApiError } from "../../api/client";
import { useAuth } from "../../hooks/useAuth";

export function LoginPage() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const redirectTarget =
    (location.state as { from?: string } | null)?.from || "/profile";

  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    if (!email.trim() || !password) {
      setErrorMsg("Please enter both your email address and password.");
      return;
    }
    setSubmitting(true);
    try {
      await login(email.trim(), password);
      navigate(redirectTarget, { replace: true });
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
          <LogIn className="h-5 w-5" aria-hidden="true" />
        </div>
        <div>
          <h2 className="text-base font-semibold text-gis-text">Sign In</h2>
          <p className="text-xs text-gis-muted">
            Urban Heat Intelligence &amp; Environmental Analytics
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

      <form onSubmit={handleSubmit} className="mt-5 space-y-4">
        <label htmlFor="login-email" className="block text-xs text-gis-muted">
          Email Address
          <input
            id="login-email"
            type="email"
            required
            autoComplete="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="researcher@example.edu"
            className="mt-1 w-full rounded-lg border border-gis-border bg-gis-surface px-3 py-2 text-xs text-gis-text placeholder:text-gis-subtle focus:border-gis-accent focus:outline-none"
          />
        </label>

        <label htmlFor="login-password" className="block text-xs text-gis-muted">
          Password
          <input
            id="login-password"
            type="password"
            required
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className="mt-1 w-full rounded-lg border border-gis-border bg-gis-surface px-3 py-2 text-xs text-gis-text focus:border-gis-accent focus:outline-none"
          />
        </label>

        <button
          type="submit"
          disabled={submitting}
          className="w-full rounded-lg border border-gis-accent/50 bg-gis-accent/20 px-4 py-2 text-xs font-semibold text-gis-accent transition hover:bg-gis-accent/30 disabled:opacity-50"
        >
          {submitting ? "Signing in..." : "Sign In"}
        </button>
      </form>

      <p className="mt-4 text-center text-xs text-gis-muted">
        Need an account?{" "}
        <Link to="/register" className="text-gis-accent hover:underline">
          Register as Standard User
        </Link>
      </p>
    </section>
  );
}
