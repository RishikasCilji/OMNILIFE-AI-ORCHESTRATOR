import { useState } from "react";
import { RecommendationsAPI } from "../api/endpoints.js";
import { useApi } from "../hooks/useApi.js";
import { errorMessage } from "../api/client.js";
import { useToast } from "../context/ToastContext.jsx";
import {
  Badge,
  Card,
  ConfidenceBar,
  EmptyState,
  ErrorState,
  Loading,
  PageHeader,
  SeverityBadge,
  StatusBadge,
} from "../components/ui.jsx";
import { formatDateTime, titleCase } from "../lib/format.js";

export default function Recommendations() {
  const [includeAll, setIncludeAll] = useState(false);
  const { data, loading, error, reload } = useApi(
    () => RecommendationsAPI.list(includeAll),
    [includeAll]
  );

  return (
    <div>
      <PageHeader
        title="Recommendations"
        subtitle="Insights your agents generated. High-impact items are flagged for human review before action."
        actions={
          <label className="flex items-center gap-2 text-sm text-slate-600">
            <input type="checkbox" checked={includeAll} onChange={(e) => setIncludeAll(e.target.checked)} />
            Show resolved
          </label>
        }
      />

      {loading && <Loading />}
      {error && <ErrorState message={error} onRetry={reload} />}
      {data && data.length === 0 && (
        <EmptyState
          title="No recommendations yet"
          hint="Run an agent analysis or ask OMNILIFE a question on the dashboard."
          icon="💡"
        />
      )}
      {data && data.length > 0 && (
        <div className="space-y-3">
          {data.map((r) => (
            <RecCard key={r.id} rec={r} onChange={reload} />
          ))}
        </div>
      )}
    </div>
  );
}

export function RecCard({ rec, onChange, reviewer = false }) {
  const [busy, setBusy] = useState(null);
  const toast = useToast();

  async function review(action) {
    setBusy(action);
    try {
      await RecommendationsAPI.review(rec.id, action);
      toast.success(`Marked ${action}.`);
      onChange();
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(null);
    }
  }

  return (
    <Card>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="font-semibold text-slate-900">{rec.title}</h3>
            <SeverityBadge severity={rec.severity} />
            <Badge tone="blue">{titleCase(rec.agent)}</Badge>
            <StatusBadge status={rec.status} />
            {rec.requires_human_review && <Badge tone="amber">Human review</Badge>}
          </div>
          <p className="mt-2 text-sm text-slate-600">{rec.description}</p>
          {rec.reason && (
            <p className="mt-1 text-xs text-slate-500"><span className="font-semibold">Why:</span> {rec.reason}</p>
          )}
          {rec.action && (
            <p className="mt-1 text-xs text-slate-500"><span className="font-semibold">Suggested next step:</span> {rec.action}</p>
          )}
          <p className="mt-2 text-xs text-slate-400">{formatDateTime(rec.created_at)}</p>
        </div>
        <div className="w-40 shrink-0">
          <ConfidenceBar value={rec.confidence} />
        </div>
      </div>

      {rec.status === "active" && (
        <div className="mt-3 flex flex-wrap gap-2 border-t border-slate-100 pt-3">
          {reviewer ? (
            <>
              <button className="btn-primary px-3 py-1.5 text-xs" disabled={busy} onClick={() => review("approve")}>
                {busy === "approve" ? "…" : "Approve"}
              </button>
              <button className="btn-danger px-3 py-1.5 text-xs" disabled={busy} onClick={() => review("reject")}>
                {busy === "reject" ? "…" : "Reject"}
              </button>
              <button className="btn-ghost px-3 py-1.5 text-xs" disabled={busy} onClick={() => review("reviewed")}>
                {busy === "reviewed" ? "…" : "Mark reviewed"}
              </button>
            </>
          ) : (
            <button className="btn-ghost px-3 py-1.5 text-xs" disabled={busy} onClick={() => review("dismiss")}>
              {busy === "dismiss" ? "…" : "Dismiss"}
            </button>
          )}
        </div>
      )}
    </Card>
  );
}
