import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext.jsx";
import { errorMessage } from "../api/client.js";
import DisclaimerBanner from "../components/DisclaimerBanner.jsx";
import { Spinner } from "../components/ui.jsx";

const DEMO_ACCOUNTS = [
  { email: "demo@omnilife.ai", role: "User (freelancer)" },
  { email: "reviewer@omnilife.ai", role: "Reviewer" },
  { email: "admin@omnilife.ai", role: "Admin" },
];

export default function Login() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const from = location.state?.from?.pathname || "/";

  const [email, setEmail] = useState("demo@omnilife.ai");
  const [password, setPassword] = useState("demo123");
  const [error, setError] = useState(null);
  const [busy, setBusy] = useState(false);

  async function onSubmit(e) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await login(email.trim(), password);
      navigate(from, { replace: true });
    } catch (err) {
      setError(errorMessage(err, "Login failed."));
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthShell>
      <h1 className="text-xl font-bold text-slate-900">Welcome back</h1>
      <p className="mt-1 text-sm text-slate-500">
        Sign in to the OMNILIFE prototype.
      </p>

      <form onSubmit={onSubmit} className="mt-5 space-y-4">
        <div>
          <label className="label">Email</label>
          <input
            className="input"
            type="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            autoComplete="username"
            required
          />
        </div>
        <div>
          <label className="label">Password</label>
          <input
            className="input"
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="current-password"
            required
          />
        </div>

        {error && (
          <p className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-600">{error}</p>
        )}

        <button className="btn-primary w-full" disabled={busy}>
          {busy && <Spinner className="h-4 w-4" />} Sign in
        </button>
      </form>

      <p className="mt-4 text-center text-sm text-slate-500">
        No account?{" "}
        <Link to="/register" className="font-semibold text-brand-600">
          Create one
        </Link>
      </p>

      <div className="mt-6 rounded-lg border border-slate-200 bg-slate-50 p-3">
        <p className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
          Demo accounts · password <code className="text-slate-700">demo123</code>
        </p>
        <div className="space-y-1">
          {DEMO_ACCOUNTS.map((a) => (
            <button
              key={a.email}
              type="button"
              onClick={() => {
                setEmail(a.email);
                setPassword("demo123");
              }}
              className="flex w-full items-center justify-between rounded-md px-2 py-1 text-left text-sm hover:bg-white"
            >
              <span className="font-medium text-slate-700">{a.email}</span>
              <span className="text-xs text-slate-400">{a.role}</span>
            </button>
          ))}
        </div>
      </div>
    </AuthShell>
  );
}

export function AuthShell({ children }) {
  return (
    <div className="flex min-h-screen items-center justify-center bg-gradient-to-br from-brand-50 via-slate-50 to-slate-100 p-4">
      <div className="w-full max-w-md">
        <div className="mb-6 flex items-center justify-center gap-2">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-brand-600 text-lg font-bold text-white">
            O
          </div>
          <div>
            <div className="text-lg font-bold text-slate-900">OMNILIFE</div>
            <div className="text-[10px] uppercase tracking-widest text-slate-400">
              AI Orchestrator
            </div>
          </div>
        </div>
        <div className="card card-pad">{children}</div>
        <div className="mt-4">
          <DisclaimerBanner />
        </div>
      </div>
    </div>
  );
}
