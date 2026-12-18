import { useState } from "react";
import { Link } from "react-router-dom";
import { useAuth } from "../context/AuthContext.jsx";
import { Card, PageHeader } from "../components/ui.jsx";
import DisclaimerBanner from "../components/DisclaimerBanner.jsx";
import { ProfileAPI } from "../api/endpoints.js";
import { errorMessage } from "../api/client.js";
import { formatDateTime } from "../lib/format.js";

export default function Settings() {
  const { user, logout } = useAuth();

  return (
    <div>
      <PageHeader title="Settings" subtitle="Your account and how this prototype handles data." />

      <div className="grid gap-6 lg:grid-cols-2">
        <Card title="Account">
          <dl className="space-y-3 text-sm">
            <Row label="Name" value={user?.full_name || "—"} />
            <Row label="Email" value={user?.email} />
            <Row label="Role" value={user?.role} />
            <Row label="Account ID" value={`#${user?.id}`} />
            <Row label="Member since" value={formatDateTime(user?.created_at)} />
            <Row label="Status" value={user?.is_active ? "Active" : "Disabled"} />
          </dl>
          <button className="btn-ghost mt-4" onClick={logout}>
            Sign out
          </button>
        </Card>

        <div className="space-y-6">
          <Card title="Data & privacy">
            <ul className="space-y-2 text-sm text-slate-600">
              <li>• All financial data in this environment is <strong>synthetic</strong>.</li>
              <li>• Documents are masked and the raw file is purged after extraction.</li>
              <li>• Sensitive values (passwords, full account/ID numbers, keys) are never logged.</li>
              <li>• Review your{" "}
                <Link to="/consent" className="font-semibold text-brand-600">consent choices</Link>{" "}
                and{" "}
                <Link to="/audit" className="font-semibold text-brand-600">audit trail</Link>{" "}
                any time.
              </li>
            </ul>
          </Card>

          <Card title="How OMNILIFE reasons">
            <ul className="space-y-2 text-sm text-slate-600">
              <li>• <strong>Rules & tools</strong> do every calculation (EMI, ratios, eligibility) — deterministically.</li>
              <li>• <strong>Retrieval (RAG)</strong> grounds scheme answers in a trusted knowledge base.</li>
              <li>• <strong>The LLM</strong> only explains results in plain language — it never computes numbers or decides eligibility.</li>
            </ul>
          </Card>
        </div>
      </div>

      <div className="mt-6">
        <DangerZone />
      </div>

      <div className="mt-6">
        <DisclaimerBanner />
      </div>
    </div>
  );
}

// Right to erasure (spec §13): a self-service, irreversible account+data deletion.
function DangerZone() {
  const { logout } = useAuth();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  async function eraseAccount() {
    const confirmed = window.confirm(
      "This permanently deletes your account and ALL associated data — profiles, " +
        "loans, portfolios, documents, recommendations and audit trail. " +
        "It cannot be undone. Continue?",
    );
    if (!confirmed) return;
    setBusy(true);
    setError(null);
    try {
      await ProfileAPI.eraseAccount();
      // The token no longer resolves to a user; clear the session and return to login.
      logout();
    } catch (err) {
      setError(errorMessage(err));
      setBusy(false);
    }
  }

  return (
    <Card title="Delete account">
      <p className="text-sm text-slate-600">
        Exercise your right to erasure. This removes your account and every piece of
        data linked to it — immediately and irreversibly.
      </p>
      {error && (
        <p className="mt-3 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-600">{error}</p>
      )}
      <button
        className="mt-4 inline-flex items-center rounded-lg border border-red-300 bg-white px-4 py-2 text-sm font-semibold text-red-600 transition hover:bg-red-50 disabled:opacity-50"
        onClick={eraseAccount}
        disabled={busy}
      >
        {busy ? "Deleting…" : "Delete my account & data"}
      </button>
    </Card>
  );
}

function Row({ label, value }) {
  return (
    <div className="flex justify-between border-b border-slate-100 pb-2">
      <dt className="text-slate-500">{label}</dt>
      <dd className="font-medium text-slate-800">{value}</dd>
    </div>
  );
}
