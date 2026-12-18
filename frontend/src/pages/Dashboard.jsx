import { useState } from "react";
import { Link } from "react-router-dom";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { DashboardAPI, OrchestratorAPI } from "../api/endpoints.js";
import { useApi } from "../hooks/useApi.js";
import { errorMessage } from "../api/client.js";
import { useAuth } from "../context/AuthContext.jsx";
import {
  Badge,
  Card,
  ConfidenceBar,
  ErrorState,
  Loading,
  PageHeader,
  Spinner,
  StatCard,
} from "../components/ui.jsx";
import AgentResultView from "../components/AgentResultView.jsx";
import { formatCurrency, formatNumber, formatPercent, titleCase } from "../lib/format.js";

const SAMPLE_QUERIES = [
  "How is my overall financial health?",
  "Can I afford a new loan right now?",
  "Which government schemes am I eligible for?",
  "Am I saving and investing enough?",
];

export default function Dashboard() {
  const { user } = useAuth();
  const { data, loading, error, reload } = useApi(() => DashboardAPI.get(), []);

  return (
    <div>
      <PageHeader
        title={`Hello, ${user?.full_name?.split(" ")[0] || "there"}`}
        subtitle="A synthetic snapshot across your four financial agents."
      />

      <Assistant />

      {loading && <Loading label="Loading your snapshot…" />}
      {error && <ErrorState message={error} onRetry={reload} />}
      {data && <Snapshot data={data} />}
    </div>
  );
}

function Snapshot({ data }) {
  const { banking, lending, investment, insurance, recommendations, notifications } = data;
  // Display arithmetic only (income − expenses − EMI); the surplus is not a decision.
  const surplus =
    Math.round(
      ((banking.monthly_income_estimate || 0) -
        (banking.monthly_expense_estimate || 0) -
        (lending.total_monthly_emi || 0)) *
        100,
    ) / 100;
  const chart = (data.cashflow_series || []).map((c) => ({
    month: c.month,
    Inflow: c.inflow,
    Outflow: c.outflow,
    Net: c.net,
  }));

  return (
    <div className="mt-6 space-y-6">
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <StatCard
          label="Balance"
          value={formatCurrency(banking.current_balance)}
          tone="brand"
          hint="Synthetic current balance"
        />
        <StatCard
          label="Monthly income (est.)"
          value={formatCurrency(banking.monthly_income_estimate)}
          hint={`Emergency fund ≈ ${formatNumber(banking.emergency_fund_months, 1)} mo`}
        />
        <StatCard
          label="Portfolio value"
          value={formatCurrency(investment.portfolio_value)}
          tone={investment.total_pnl >= 0 ? "positive" : "negative"}
          hint={`P&L ${formatCurrency(investment.total_pnl)}`}
        />
        <StatCard
          label="Debt-to-income"
          value={formatPercent(lending.debt_to_income)}
          tone={lending.debt_to_income > 0.4 ? "negative" : "positive"}
          hint={`${lending.active_loans} active loan(s)`}
        />
      </div>

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-3">
        <StatCard
          label="Monthly expenses (est.)"
          value={formatCurrency(banking.monthly_expense_estimate)}
          hint="Average outflow across recent months"
        />
        <StatCard
          label="Monthly EMI"
          value={formatCurrency(lending.total_monthly_emi)}
          hint={`${lending.active_loans} active loan(s)`}
        />
        <StatCard
          label="Monthly surplus"
          value={formatCurrency(surplus)}
          tone={surplus >= 0 ? "positive" : "negative"}
          hint="Income − expenses − EMI"
        />
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        <Card title="6-month cashflow" subtitle="Synthetic inflow vs outflow" className="lg:col-span-2">
          {chart.length === 0 ? (
            <p className="py-10 text-center text-sm text-slate-400">No transactions yet.</p>
          ) : (
            <div className="h-64 w-full">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={chart} margin={{ top: 10, right: 10, left: 0, bottom: 0 }}>
                  <defs>
                    <linearGradient id="in" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#10b981" stopOpacity={0.4} />
                      <stop offset="95%" stopColor="#10b981" stopOpacity={0} />
                    </linearGradient>
                    <linearGradient id="out" x1="0" y1="0" x2="0" y2="1">
                      <stop offset="5%" stopColor="#ef4444" stopOpacity={0.35} />
                      <stop offset="95%" stopColor="#ef4444" stopOpacity={0} />
                    </linearGradient>
                  </defs>
                  <CartesianGrid strokeDasharray="3 3" stroke="#eef1f6" />
                  <XAxis dataKey="month" tick={{ fontSize: 12 }} stroke="#94a3b8" />
                  <YAxis
                    tick={{ fontSize: 12 }}
                    stroke="#94a3b8"
                    tickFormatter={(v) => formatCurrency(v, { compact: true })}
                    width={70}
                  />
                  <Tooltip formatter={(v) => formatCurrency(v)} />
                  <Area type="monotone" dataKey="Inflow" stroke="#10b981" fill="url(#in)" strokeWidth={2} />
                  <Area type="monotone" dataKey="Outflow" stroke="#ef4444" fill="url(#out)" strokeWidth={2} />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          )}
        </Card>

        <div className="space-y-4">
          <MiniStat
            to="/insurance"
            label="Insurance coverage"
            value={formatCurrency(insurance.total_coverage, { compact: true })}
            note={`${insurance.policies} policy(ies)`}
          />
          <MiniStat
            to="/recommendations"
            label="Active recommendations"
            value={recommendations.active}
            note={`${recommendations.pending_review} awaiting review`}
          />
          <MiniStat
            to="/notifications"
            label="Unread notifications"
            value={notifications.unread}
            note="Alerts from your agents"
          />
          <MiniStat
            to="/investments"
            label="Cash to invest"
            value={formatCurrency(investment.cash_balance, { compact: true })}
            note={`${investment.holdings_count} holding(s)`}
          />
        </div>
      </div>
    </div>
  );
}

function MiniStat({ to, label, value, note }) {
  return (
    <Link to={to} className="card card-pad block transition hover:border-brand-300 hover:shadow">
      <div className="text-xs font-semibold uppercase tracking-wide text-slate-500">{label}</div>
      <div className="mt-1 text-xl font-bold text-slate-900">{value}</div>
      <div className="mt-0.5 text-xs text-slate-400">{note}</div>
    </Link>
  );
}

// The multi-agent showcase: a natural-language query routed to the orchestrator.
function Assistant() {
  const [query, setQuery] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);

  async function ask(q) {
    const text = (q ?? query).trim();
    if (!text) return;
    setQuery(text);
    setBusy(true);
    setError(null);
    try {
      setResult(await OrchestratorAPI.run(text));
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card
      title="Ask OMNILIFE"
      subtitle="Your question is routed to the relevant agents — the LLM only explains, calculations stay deterministic."
    >
      <div className="flex flex-col gap-3">
        <div className="flex gap-2">
          <input
            className="input"
            placeholder="e.g. How is my financial health and what schemes fit me?"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && ask()}
          />
          <button className="btn-primary shrink-0" onClick={() => ask()} disabled={busy}>
            {busy ? <Spinner className="h-4 w-4" /> : "Ask"}
          </button>
        </div>
        <div className="flex flex-wrap gap-2">
          {SAMPLE_QUERIES.map((s) => (
            <button
              key={s}
              onClick={() => ask(s)}
              disabled={busy}
              className="chip bg-slate-100 text-slate-600 hover:bg-slate-200"
            >
              {s}
            </button>
          ))}
        </div>
      </div>

      {error && <p className="mt-4 rounded-lg bg-red-50 px-3 py-2 text-sm text-red-600">{error}</p>}

      {result && (
        <div className="mt-5 space-y-4 border-t border-slate-100 pt-4">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-semibold uppercase tracking-wide text-slate-500">
              Routed to
            </span>
            {result.intents?.map((i) => (
              <Badge key={i} tone="blue">
                {titleCase(i)}
              </Badge>
            ))}
            <span className="ml-auto text-xs text-slate-400">
              engine: {result.engine}
            </span>
          </div>

          <ConfidenceBar value={result.overall_confidence} />
          {result.requires_human_review && (
            <Badge tone="amber">Flagged for human review</Badge>
          )}

          <div className="grid gap-4 md:grid-cols-2">
            {Object.entries(result.agents || {}).map(([name, res]) => (
              <div key={name} className="rounded-lg border border-slate-200 p-4">
                <AgentResultView result={res} name={name} />
              </div>
            ))}
          </div>

          <p className="text-xs text-slate-400">{result.disclaimer}</p>
        </div>
      )}
    </Card>
  );
}
