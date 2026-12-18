import { useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { BankingAPI } from "../api/endpoints.js";
import { useApi } from "../hooks/useApi.js";
import { errorMessage } from "../api/client.js";
import {
  Badge,
  Card,
  ErrorState,
  Loading,
  PageHeader,
  Spinner,
  StatCard,
} from "../components/ui.jsx";
import AgentResultView from "../components/AgentResultView.jsx";
import { formatCurrency, formatDate, formatPercent, titleCase } from "../lib/format.js";

export default function Banking() {
  const summary = useApi(() => BankingAPI.summary(), []);
  const cashflow = useApi(() => BankingAPI.cashflow(6), []);
  const txns = useApi(() => BankingAPI.transactions(200), []);

  return (
    <div>
      <PageHeader
        title="Banking"
        subtitle="Synthetic account summary, cashflow and transactions — analysed by the Banking agent."
        actions={<AnalyzeButton />}
      />

      {summary.loading && <Loading />}
      {summary.error && <ErrorState message={summary.error} onRetry={summary.reload} />}
      {summary.data && (
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
          <StatCard label="Current balance" value={formatCurrency(summary.data.current_balance)} tone="brand" />
          <StatCard label="Monthly income" value={formatCurrency(summary.data.monthly_income_estimate)} />
          <StatCard label="Monthly expense" value={formatCurrency(summary.data.monthly_expense_estimate)} />
          <StatCard
            label="Income volatility"
            value={formatPercent(summary.data.income_volatility)}
            tone={summary.data.income_volatility > 0.3 ? "negative" : "positive"}
            hint={titleCase(summary.data.income_frequency)}
          />
        </div>
      )}

      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <Card title="Cashflow" subtitle="Inflow vs outflow by month">
          {cashflow.loading && <Loading />}
          {cashflow.error && <ErrorState message={cashflow.error} onRetry={cashflow.reload} />}
          {cashflow.data && (
            <>
              <div className="h-64 w-full">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={cashflow.data.series}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#eef1f6" />
                    <XAxis dataKey="month" tick={{ fontSize: 12 }} stroke="#94a3b8" />
                    <YAxis
                      tick={{ fontSize: 12 }}
                      stroke="#94a3b8"
                      width={70}
                      tickFormatter={(v) => formatCurrency(v, { compact: true })}
                    />
                    <Tooltip formatter={(v) => formatCurrency(v)} />
                    <Legend />
                    <Bar dataKey="inflow" name="Inflow" fill="#10b981" radius={[4, 4, 0, 0]} />
                    <Bar dataKey="outflow" name="Outflow" fill="#ef4444" radius={[4, 4, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
              <div className="mt-3 flex flex-wrap gap-4 text-sm text-slate-600">
                <span>Total in: <strong className="text-emerald-600">{formatCurrency(cashflow.data.total_inflow)}</strong></span>
                <span>Total out: <strong className="text-red-600">{formatCurrency(cashflow.data.total_outflow)}</strong></span>
                <span>Net: <strong>{formatCurrency(cashflow.data.net)}</strong></span>
              </div>
            </>
          )}
        </Card>

        <Card title="Recent transactions" subtitle="Latest 50 synthetic entries">
          {txns.loading && <Loading />}
          {txns.error && <ErrorState message={txns.error} onRetry={txns.reload} />}
          {txns.data && (
            <div className="max-h-72 overflow-y-auto">
              <table className="w-full text-sm">
                <thead className="sticky top-0 bg-white text-left text-xs uppercase text-slate-400">
                  <tr>
                    <th className="py-2">Date</th>
                    <th>Category</th>
                    <th className="text-right">Amount</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {txns.data.map((t) => (
                    <tr key={t.id}>
                      <td className="py-2 text-slate-500">{formatDate(t.transaction_date)}</td>
                      <td>
                        <span className="text-slate-700">{titleCase(t.category)}</span>
                        <Badge tone={t.transaction_type === "credit" ? "green" : "slate"}>
                          {t.transaction_type}
                        </Badge>
                      </td>
                      <td className={`text-right font-medium ${t.transaction_type === "credit" ? "text-emerald-600" : "text-slate-700"}`}>
                        {t.transaction_type === "credit" ? "+" : "−"}
                        {formatCurrency(t.amount)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}

// Reusable analyze button + drawer used across the domain pages.
export function AnalyzeButton({ label = "Run agent analysis", run }) {
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const runner = run || (() => BankingAPI.analyze());

  async function go() {
    setBusy(true);
    setError(null);
    try {
      setResult(await runner());
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="relative">
      <button className="btn-primary" onClick={go} disabled={busy}>
        {busy ? <Spinner className="h-4 w-4" /> : "🔎"} {label}
      </button>
      {(result || error) && (
        <AnalysisModal result={result} error={error} onClose={() => { setResult(null); setError(null); }} />
      )}
    </div>
  );
}

function AnalysisModal({ result, error, onClose }) {
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-black/40 p-4">
      <div className="mt-10 w-full max-w-2xl rounded-xl bg-white p-6 shadow-xl">
        <div className="mb-4 flex items-center justify-between">
          <h3 className="text-lg font-semibold text-slate-900">Agent analysis</h3>
          <button className="btn-ghost" onClick={onClose}>Close</button>
        </div>
        {error ? (
          <p className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-600">{error}</p>
        ) : (
          <AgentResultView result={result} />
        )}
      </div>
    </div>
  );
}
