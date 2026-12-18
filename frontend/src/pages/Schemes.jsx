import { useState } from "react";
import { Link } from "react-router-dom";
import { SchemesAPI } from "../api/endpoints.js";
import { useApi } from "../hooks/useApi.js";
import { errorMessage } from "../api/client.js";
import {
  Badge,
  Card,
  EmptyState,
  ErrorState,
  Loading,
  PageHeader,
  Spinner,
} from "../components/ui.jsx";
import { formatDate, titleCase } from "../lib/format.js";

const TABS = [
  { key: "match", label: "Matched for you" },
  { key: "eligibility", label: "Eligibility check" },
  { key: "browse", label: "Browse & search" },
];

// Deterministic 5-bucket eligibility taxonomy → badge label + tone.
const ELIGIBILITY_STATUS = {
  potentially_eligible: { label: "Likely eligible", tone: "green" },
  possibly_eligible: { label: "Possibly eligible", tone: "blue" },
  eligible_if_verified: { label: "Eligible if verified", tone: "amber" },
  not_enough_information: { label: "Need more info", tone: "amber" },
  likely_not_eligible: { label: "Likely not eligible", tone: "red" },
};

function statusBadge(e) {
  if (e.status && ELIGIBILITY_STATUS[e.status]) return ELIGIBILITY_STATUS[e.status];
  return e.eligible
    ? { label: "Likely eligible", tone: "green" }
    : { label: "Check criteria", tone: "slate" };
}

export default function Schemes() {
  const [tab, setTab] = useState("match");
  const [detail, setDetail] = useState(null);

  return (
    <div>
      <PageHeader
        title="Government schemes"
        subtitle="Retrieval over a trusted knowledge base + deterministic eligibility rules. Always verify at the official source."
      />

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

      {tab === "match" && <MatchTab onOpen={setDetail} />}
      {tab === "eligibility" && <EligibilityTab onOpen={setDetail} />}
      {tab === "browse" && <BrowseTab onOpen={setDetail} />}

      {detail && <SchemeDetail code={detail} onClose={() => setDetail(null)} />}
    </div>
  );
}

function MatchTab({ onOpen }) {
  const { data, loading, error, reload } = useApi(() => SchemesAPI.recommendations(), []);
  const results = data?.results || [];

  return (
    <div className="space-y-4">
      <Card
        title="Matched for you"
        subtitle="Ranked by relevance to your saved profile and the occupations/toggles you enabled — not a probability of eligibility. Each scheme's own rules are checked separately."
      >
        {loading && <Loading label="Matching schemes to your profile…" />}
        {error && <ErrorState message={error} onRetry={reload} />}
        {data && results.length === 0 && (
          <EmptyState
            title="No schemes to recommend yet"
            hint={data.empty_state_reason || "Add occupations or profile details, then try again."}
            icon="🏛️"
          />
        )}
        {results.length > 0 && (
          <SchemeGrid results={results} onOpen={onOpen} showRelevance />
        )}
      </Card>
      {data && <ProfileHint data={data} />}
    </div>
  );
}

function EligibilityTab({ onOpen }) {
  const { data, loading, error, reload } = useApi(() => SchemesAPI.eligibility(), []);
  const results = data?.results || [];

  return (
    <div className="space-y-4">
      {loading && <Loading label="Evaluating eligibility rules…" />}
      {error && <ErrorState message={error} onRetry={reload} />}
      {data && results.length === 0 && (
        <EmptyState
          title="No schemes to evaluate"
          hint={data.empty_state_reason || "Load the knowledge base or complete your profile."}
          icon="🏛️"
        />
      )}
      {data && results.length > 0 && (
        <>
          <div className="flex flex-wrap items-center gap-2 text-xs text-slate-500">
            <span>
              Evaluated <strong>{data.evaluated}</strong> of{" "}
              <strong>{data.knowledge_base_size}</strong> schemes in the knowledge base.
            </span>
            {Object.entries(data.counts || {}).map(([status, n]) => (
              <Badge key={status} tone={ELIGIBILITY_STATUS[status]?.tone || "slate"}>
                {ELIGIBILITY_STATUS[status]?.label || titleCase(status)}: {n}
              </Badge>
            ))}
          </div>
          <SchemeGrid results={results} onOpen={onOpen} />
        </>
      )}
      {data && <ProfileHint data={data} />}
    </div>
  );
}

// Profile fields the user can fill in to turn "need more info" into a real answer.
function ProfileHint({ data }) {
  if (!data?.missing_profile_fields?.length) return null;
  return (
    <div className="rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800">
      Some results need more information. Add{" "}
      <strong>{data.missing_profile_fields.join(", ")}</strong> in your{" "}
      <Link to="/profile" className="font-semibold underline">profile</Link>{" "}
      and re-run the check.
    </div>
  );
}

function SchemeGrid({ results, onOpen, showRelevance = false }) {
  return (
    <div className="grid gap-3 md:grid-cols-2">
      {results.map((e) => {
        const badge = statusBadge(e);
        return (
          <div key={e.scheme_code} className="card card-pad">
            <div className="flex items-start justify-between gap-2">
              <button
                className="text-left font-semibold text-slate-800 hover:text-brand-600"
                onClick={() => onOpen(e.scheme_code)}
              >
                {e.scheme_name}
              </button>
              <Badge tone={badge.tone}>{badge.label}</Badge>
            </div>
            <div className="mt-2 space-y-1 text-xs">
              {e.matched_signals?.length > 0 && (
                <p className="text-brand-600">◆ Relevant to: {e.matched_signals.join(", ")}</p>
              )}
              {e.matched.length > 0 && <p className="text-emerald-600">✓ {e.matched.join(", ")}</p>}
              {e.failed?.length > 0 && <p className="text-red-500">✗ {e.failed.join(", ")}</p>}
              {e.needs_info?.length > 0 && (
                <p className="text-amber-600">? Missing: {e.needs_info.join(", ")}</p>
              )}
              {e.unverifiable?.length > 0 && (
                <p className="text-slate-400">⚑ Verify officially: {e.unverifiable.join("; ")}</p>
              )}
              {showRelevance && e.relevance_reasons?.length > 0 && (
                <p className="text-slate-400">Ranked because: {e.relevance_reasons.join("; ")}</p>
              )}
            </div>
            <div className="mt-2 flex flex-wrap items-center gap-2 text-[11px] text-slate-400">
              {e.last_verified && <span>Criteria last verified {formatDate(e.last_verified)}</span>}
              {e.official_source && (
                <a
                  className="underline hover:text-brand-600"
                  href={e.official_source}
                  target="_blank"
                  rel="noreferrer"
                >
                  Official source
                </a>
              )}
            </div>
          </div>
        );
      })}
    </div>
  );
}

function BrowseTab({ onOpen }) {
  const [query, setQuery] = useState("");
  const [keyword, setKeyword] = useState("");
  const [results, setResults] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [filters, setFilters] = useState({ state: "", category: "", beneficiary: "" });
  const options = useApi(() => SchemesAPI.filters(), []);
  const all = useApi(
    () =>
      SchemesAPI.list({
        state: filters.state || undefined,
        category: filters.category || undefined,
        beneficiary: filters.beneficiary || undefined,
        q: keyword.trim() || undefined,
      }),
    [filters.state, filters.category, filters.beneficiary, keyword]
  );

  const setFilter = (k) => (e) => setFilters((f) => ({ ...f, [k]: e.target.value }));

  async function search(e) {
    e?.preventDefault();
    if (!query.trim()) {
      setResults(null);
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const res = await SchemesAPI.search(query.trim(), 8);
      setResults(res?.candidates || []);
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-4">
      <Card title="Semantic search" subtitle="Retrieval over the scheme knowledge base">
        <form onSubmit={search} className="flex gap-2">
          <input
            className="input"
            placeholder="e.g. accident insurance for gig workers, girl child savings, crop loan…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
          <button className="btn-primary shrink-0" disabled={busy}>
            {busy ? <Spinner className="h-4 w-4" /> : "Search"}
          </button>
        </form>

        {error && <p className="mt-3 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-600">{error}</p>}

        {results && (
          <div className="mt-4 space-y-2">
            {results.length === 0 && <p className="text-sm text-slate-400">No matches.</p>}
            {results.map((r) => (
              <button
                key={r.scheme_code}
                onClick={() => onOpen(r.scheme_code)}
                className="block w-full rounded-lg border border-slate-200 p-3 text-left hover:border-brand-300"
              >
                <div className="flex items-center justify-between">
                  <span className="font-medium text-slate-800">{r.scheme_name}</span>
                  <Badge tone="blue">relevance {r.score?.toFixed?.(2) ?? r.score}</Badge>
                </div>
                {r.snippet && <p className="mt-1 line-clamp-2 text-xs text-slate-500">{r.snippet}</p>}
              </button>
            ))}
          </div>
        )}
      </Card>

      <Card title="All schemes" subtitle={`${all.data?.length ?? 0} match your filters`}>
        <div className="mb-3">
          <input
            className="input"
            placeholder="Keyword search — name, benefit, occupation, category or issuing authority…"
            value={keyword}
            onChange={(e) => setKeyword(e.target.value)}
          />
        </div>
        <div className="mb-4 grid gap-2 sm:grid-cols-3">
          <select className="input" value={filters.state} onChange={setFilter("state")}>
            <option value="">All states</option>
            {(options.data?.states || []).map((s) => (
              <option key={s} value={s}>{s}</option>
            ))}
          </select>
          <select className="input" value={filters.category} onChange={setFilter("category")}>
            <option value="">All categories</option>
            {(options.data?.categories || []).map((c) => (
              <option key={c} value={c}>{titleCase(c)}</option>
            ))}
          </select>
          <select className="input" value={filters.beneficiary} onChange={setFilter("beneficiary")}>
            <option value="">All beneficiaries</option>
            {(options.data?.beneficiary_groups || []).map((b) => (
              <option key={b} value={b}>{b}</option>
            ))}
          </select>
        </div>
        {all.loading && <Loading />}
        {all.error && <ErrorState message={all.error} onRetry={all.reload} />}
        {all.data && all.data.length === 0 && (
          <EmptyState
            title="No schemes match these filters"
            hint={keyword ? "Try a different keyword or clear a filter." : "Try clearing a filter."}
            icon="🔎"
          />
        )}
        {all.data && all.data.length > 0 && (
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {all.data.map((s) => (
              <div key={s.scheme_code} className="rounded-lg border border-slate-200 p-3">
                <button
                  className="text-left font-medium text-slate-800 hover:text-brand-600"
                  onClick={() => onOpen(s.scheme_code)}
                >
                  {s.scheme_name}
                </button>
                <div className="mt-1 flex flex-wrap gap-1">
                  <Badge tone="purple">{titleCase(s.category)}</Badge>
                  <Badge>{s.state}</Badge>
                  {s.scheme_level && <Badge tone="blue">{titleCase(s.scheme_level)}</Badge>}
                </div>
                {s.issuing_authority && (
                  <p className="mt-1 text-[11px] text-slate-400">{s.issuing_authority}</p>
                )}
                <div className="mt-1 flex flex-wrap gap-2 text-[11px]">
                  {s.official_source && (
                    <a
                      className="underline text-slate-500 hover:text-brand-600"
                      href={s.official_source}
                      target="_blank"
                      rel="noreferrer"
                    >
                      Official source
                    </a>
                  )}
                  {s.application_url && (
                    <a
                      className="underline text-slate-500 hover:text-brand-600"
                      href={s.application_url}
                      target="_blank"
                      rel="noreferrer"
                    >
                      Apply
                    </a>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </Card>
    </div>
  );
}

function SchemeDetail({ code, onClose }) {
  const { data, loading, error } = useApi(() => SchemesAPI.get(code), [code]);

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-black/40 p-4" onClick={onClose}>
      <div className="mt-10 w-full max-w-2xl rounded-xl bg-white p-6 shadow-xl" onClick={(e) => e.stopPropagation()}>
        {loading && <Loading />}
        {error && <ErrorState message={error} />}
        {data && (
          <>
            <div className="mb-3 flex items-start justify-between">
              <div>
                <h3 className="text-lg font-semibold text-slate-900">{data.scheme_name}</h3>
                <div className="mt-1 flex flex-wrap gap-1">
                  <Badge tone="purple">{titleCase(data.category)}</Badge>
                  <Badge>{data.state}</Badge>
                  <Badge tone="slate">{data.scheme_code}</Badge>
                </div>
              </div>
              <button className="btn-ghost" onClick={onClose}>Close</button>
            </div>

            {data.benefits && (
              <Section label="Benefits">{data.benefits}</Section>
            )}
            {data.limitations && (
              <Section label="Limitations">{data.limitations}</Section>
            )}
            {data.eligibility_text && (
              <Section label="Eligibility">{data.eligibility_text}</Section>
            )}
            <Section label="Details">
              <div className="grid grid-cols-2 gap-x-4 gap-y-1">
                {data.issuing_authority && <span>Issued by: {data.issuing_authority}</span>}
                {data.scheme_level && <span>Level: {titleCase(data.scheme_level)}</span>}
                {data.target_group && <span>Who it is for: {data.target_group}</span>}
                {data.income_limit != null && (
                  <span>Income limit: ₹{Number(data.income_limit).toLocaleString("en-IN")}</span>
                )}
                {data.minimum_age != null || data.maximum_age != null ? (
                  <span>
                    Age: {data.minimum_age ?? "—"}–{data.maximum_age ?? "—"}
                  </span>
                ) : null}
              </div>
            </Section>
            {data.conditions_to_verify?.length > 0 && (
              <Section label="Conditions to verify officially">
                <ul className="list-disc pl-5">
                  {data.conditions_to_verify.map((c, i) => (
                    <li key={i}>{c}</li>
                  ))}
                </ul>
              </Section>
            )}
            {data.documents_required?.length > 0 && (
              <Section label="Documents required">
                <ul className="list-disc pl-5">
                  {data.documents_required.map((d, i) => (
                    <li key={i}>{d}</li>
                  ))}
                </ul>
              </Section>
            )}
            {data.application_method && (
              <Section label="How to apply">{data.application_method}</Section>
            )}
            {data.application_url && (
              <Section label="Official application link">
                <a
                  className="break-all font-medium text-brand-600 underline"
                  href={data.application_url}
                  target="_blank"
                  rel="noreferrer"
                >
                  {data.application_url}
                </a>
              </Section>
            )}

            <div className="mt-4 rounded-lg bg-amber-50 p-3 text-xs text-amber-800">
              Criteria shown are from this curated knowledge base and may be incomplete
              {data.verification_status ? ` (verification: ${titleCase(data.verification_status)})` : ""}.
              Always verify at the official source
              {data.official_source ? (
                <>
                  :{" "}
                  <a className="font-semibold underline" href={data.official_source} target="_blank" rel="noreferrer">
                    {data.official_source}
                  </a>
                </>
              ) : (
                "."
              )}
              {data.last_verified && <> · last verified {formatDate(data.last_verified)}</>}
              {data.last_reviewed && <> · last reviewed {formatDate(data.last_reviewed)}</>}
            </div>
          </>
        )}
      </div>
    </div>
  );
}

function Section({ label, children }) {
  return (
    <div className="mb-3">
      <div className="text-xs font-semibold uppercase tracking-wide text-slate-400">{label}</div>
      <div className="mt-1 text-sm text-slate-700">{children}</div>
    </div>
  );
}
