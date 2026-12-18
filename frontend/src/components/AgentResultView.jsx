import { Badge, ConfidenceBar, SeverityBadge, StatusBadge } from "./ui.jsx";
import { titleCase } from "../lib/format.js";

// Renders the standardised AgentResult contract returned by every agent's
// /analyze endpoint and by the orchestrator's per-agent entries.
export default function AgentResultView({ result, name }) {
  if (!result) return null;
  const {
    agent,
    status,
    confidence = 0,
    confidence_band,
    findings = [],
    recommendations = [],
    inputs_used = [],
    tools_used = [],
    rag_sources = [],
    narrative,
    requires_human_review,
    execution_time_ms,
  } = result;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-semibold text-slate-800">
          {titleCase(name || agent)} agent
        </span>
        <StatusBadge status={status} />
        {requires_human_review && <Badge tone="amber">Needs human review</Badge>}
        {typeof execution_time_ms === "number" && (
          <span className="text-xs text-slate-400">{execution_time_ms} ms</span>
        )}
      </div>

      <ConfidenceBar value={confidence} band={confidence_band} />

      {narrative && (
        <p className="rounded-lg bg-slate-50 p-3 text-sm italic text-slate-600">
          {narrative}
        </p>
      )}

      {findings.length > 0 && (
        <div>
          <h4 className="mb-1 text-xs font-semibold uppercase tracking-wide text-slate-500">
            Findings
          </h4>
          <ul className="list-disc space-y-1 pl-5 text-sm text-slate-700">
            {findings.map((f, i) => (
              <li key={i}>{f}</li>
            ))}
          </ul>
        </div>
      )}

      {recommendations.length > 0 && (
        <div>
          <h4 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
            Recommendations
          </h4>
          <div className="space-y-2">
            {recommendations.map((r, i) => (
              <div key={i} className="rounded-lg border border-slate-200 p-3">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium text-slate-800">{r.title}</span>
                  {r.severity && <SeverityBadge severity={r.severity} />}
                </div>
                {r.description && (
                  <p className="mt-1 text-sm text-slate-600">{r.description}</p>
                )}
                {r.reason && (
                  <p className="mt-1 text-xs text-slate-500">
                    <span className="font-semibold">Why:</span> {r.reason}
                  </p>
                )}
                {r.action && (
                  <p className="mt-1 text-xs text-slate-500">
                    <span className="font-semibold">Suggested next step:</span> {r.action}
                  </p>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {(inputs_used.length > 0 || tools_used.length > 0 || rag_sources.length > 0) && (
        <div className="grid gap-3 border-t border-slate-100 pt-3 text-xs text-slate-500 sm:grid-cols-3">
          <MetaList label="Inputs used" items={inputs_used} />
          <MetaList label="Deterministic tools" items={tools_used} />
          <MetaList label="Knowledge sources" items={rag_sources} />
        </div>
      )}
    </div>
  );
}

function MetaList({ label, items }) {
  if (!items || items.length === 0) return null;
  return (
    <div>
      <div className="mb-1 font-semibold uppercase tracking-wide">{label}</div>
      <ul className="space-y-0.5">
        {items.map((it, i) => (
          <li key={i} className="truncate" title={String(it)}>
            • {String(it)}
          </li>
        ))}
      </ul>
    </div>
  );
}
