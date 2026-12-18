import { useState } from "react";
import { AuditAPI } from "../api/endpoints.js";
import { useApi } from "../hooks/useApi.js";
import {
  Badge,
  Card,
  EmptyState,
  ErrorState,
  Loading,
  PageHeader,
  StatusBadge,
} from "../components/ui.jsx";
import DisclaimerBanner from "../components/DisclaimerBanner.jsx";
import { formatDateTime, titleCase } from "../lib/format.js";

const TABS = [
  { key: "runs", label: "Agent runs" },
  { key: "logs", label: "Activity log" },
];

export default function Audit() {
  const [tab, setTab] = useState("runs");

  return (
    <div>
      <PageHeader
        title="Privacy & audit"
        subtitle="A transparent trail of every agent decision and account action. This is your data — nothing sensitive is logged."
      />

      <div className="mb-4 rounded-lg border border-slate-200 bg-white p-4 text-sm text-slate-600">
        <p className="font-medium text-slate-800">What we log — and what we never log</p>
        <ul className="mt-2 list-disc space-y-1 pl-5">
          <li>Logged: which agent ran, which deterministic tools and knowledge sources it used, its confidence, and timing.</li>
          <li>Never logged: passwords, full account numbers, full identity documents, API keys, or unmasked PII.</li>
        </ul>
      </div>

      <div className="mb-4 flex gap-1 rounded-lg border border-slate-200 bg-white p-1">
        {TABS.map((t) => (
          <button
            key={t.key}
            onClick={() => setTab(t.key)}
            className={`flex-1 rounded-md px-3 py-2 text-sm font-medium transition ${
              tab === t.key ? "bg-brand-600 text-white" : "text-slate-600 hover:bg-slate-100"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>

      {tab === "runs" ? <AgentRuns /> : <ActivityLog />}

      <div className="mt-6">
        <DisclaimerBanner />
      </div>
    </div>
  );
}

function AgentRuns() {
  const { data, loading, error, reload } = useApi(() => AuditAPI.agentRuns(50), []);
  if (loading) return <Loading />;
  if (error) return <ErrorState message={error} onRetry={reload} />;
  if (!data || data.length === 0)
    return <EmptyState title="No agent runs yet" hint="Run an analysis to populate the trace." icon="🔍" />;

  return (
    <div className="space-y-2">
      {data.map((r) => (
        <Card key={r.id}>
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <span className="font-semibold text-slate-800">{titleCase(r.agent_name)}</span>
              <StatusBadge status={r.status} />
              {r.human_override && <Badge tone="purple">Human override</Badge>}
            </div>
            <div className="text-xs text-slate-400">
              {formatDateTime(r.created_at)} · {r.execution_time_ms} ms · conf {Math.round((r.confidence || 0) * 100)}%
            </div>
          </div>
          {r.decision && <p className="mt-2 text-sm text-slate-600">{r.decision}</p>}
          <div className="mt-2 grid gap-2 text-xs text-slate-500 sm:grid-cols-3">
            <Meta label="Tools" items={r.tools_used} />
            <Meta label="Knowledge sources" items={r.rag_sources} />
            <div>
              <div className="font-semibold uppercase tracking-wide">Request</div>
              <div className="font-mono text-slate-600">{r.request_id?.slice(0, 12) || "—"}</div>
            </div>
          </div>
        </Card>
      ))}
    </div>
  );
}

function ActivityLog() {
  const { data, loading, error, reload } = useApi(() => AuditAPI.logs(80), []);
  if (loading) return <Loading />;
  if (error) return <ErrorState message={error} onRetry={reload} />;
  if (!data || data.length === 0)
    return <EmptyState title="No activity yet" icon="🗒️" />;

  return (
    <Card>
      <div className="max-h-[32rem] overflow-y-auto">
        <table className="w-full text-sm">
          <thead className="sticky top-0 bg-white text-left text-xs uppercase text-slate-400">
            <tr>
              <th className="py-2">When</th>
              <th>Action</th>
              <th>Agent</th>
              <th>Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {data.map((l) => (
              <tr key={l.id}>
                <td className="py-2 text-slate-500">{formatDateTime(l.created_at)}</td>
                <td className="font-medium text-slate-700">{l.action}</td>
                <td className="text-slate-500">{l.agent ? titleCase(l.agent) : "—"}</td>
                <td><StatusBadge status={l.status} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

function Meta({ label, items }) {
  return (
    <div>
      <div className="font-semibold uppercase tracking-wide">{label}</div>
      {items && items.length > 0 ? (
        <div className="mt-0.5 flex flex-wrap gap-1">
          {items.map((it, i) => (
            <span key={i} className="chip bg-slate-100 text-slate-600">{it}</span>
          ))}
        </div>
      ) : (
        <div className="text-slate-400">—</div>
      )}
    </div>
  );
}
