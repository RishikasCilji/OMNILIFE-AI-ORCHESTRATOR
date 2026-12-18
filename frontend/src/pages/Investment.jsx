import { useState } from "react";
import {
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
} from "recharts";
import { InvestmentAPI } from "../api/endpoints.js";
import { useApi } from "../hooks/useApi.js";
import { errorMessage } from "../api/client.js";
import { useToast } from "../context/ToastContext.jsx";
import {
  Card,
  EmptyState,
  ErrorState,
  Field,
  Loading,
  PageHeader,
  Spinner,
  StatCard,
} from "../components/ui.jsx";
import { AnalyzeButton } from "./Banking.jsx";
import { formatCurrency, formatDateTime } from "../lib/format.js";

const PIE_COLORS = ["#3366ff", "#10b981", "#f59e0b", "#8b5cf6", "#ef4444", "#06b6d4"];

export default function Investment() {
  const portfolio = useApi(() => InvestmentAPI.portfolio(), []);
  const quotes = useApi(() => InvestmentAPI.quotes(), []);
  const trades = useApi(() => InvestmentAPI.trades(), []);

  const reloadAll = () => {
    portfolio.reload();
    quotes.reload();
    trades.reload();
  };

  return (
    <div>
      <PageHeader
        title="Investment simulator"
        subtitle="A paper-trading portfolio on synthetic prices. No real market data, brokers, or money."
        actions={<AnalyzeButton run={() => InvestmentAPI.analyze()} />}
      />

      {portfolio.loading && <Loading />}
      {portfolio.error && <ErrorState message={portfolio.error} onRetry={portfolio.reload} />}
      {portfolio.data && (
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
          <StatCard label="Total value" value={formatCurrency(portfolio.data.total_value)} tone="brand" />
          <StatCard label="Cash balance" value={formatCurrency(portfolio.data.cash_balance)} />
          <StatCard label="Holdings value" value={formatCurrency(portfolio.data.holdings_value)} />
          <StatCard
            label="Total P&L"
            value={formatCurrency(portfolio.data.total_pnl)}
            tone={portfolio.data.total_pnl >= 0 ? "positive" : "negative"}
            hint={`vs ${formatCurrency(portfolio.data.starting_cash)} start`}
          />
        </div>
      )}

      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <Card title="Holdings" className="lg:col-span-2">
          {portfolio.data && portfolio.data.holdings.length === 0 && (
            <EmptyState title="No holdings" hint="Buy an instrument below to build your paper portfolio." icon="📈" />
          )}
          {portfolio.data && portfolio.data.holdings.length > 0 && (
            <div className="grid gap-4 md:grid-cols-2">
              <div className="h-56">
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie
                      data={portfolio.data.holdings}
                      dataKey="market_value"
                      nameKey="symbol"
                      innerRadius={45}
                      outerRadius={80}
                      paddingAngle={2}
                    >
                      {portfolio.data.holdings.map((_, i) => (
                        <Cell key={i} fill={PIE_COLORS[i % PIE_COLORS.length]} />
                      ))}
                    </Pie>
                    <Tooltip formatter={(v) => formatCurrency(v)} />
                  </PieChart>
                </ResponsiveContainer>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead className="text-left text-xs uppercase text-slate-400">
                    <tr>
                      <th className="py-1">Symbol</th>
                      <th className="text-right">Qty</th>
                      <th className="text-right">Value</th>
                      <th className="text-right">P&L</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {portfolio.data.holdings.map((h) => (
                      <tr key={h.symbol}>
                        <td className="py-1.5 font-medium text-slate-700">{h.symbol}</td>
                        <td className="text-right">{h.quantity}</td>
                        <td className="text-right">{formatCurrency(h.market_value)}</td>
                        <td className={`text-right font-medium ${h.unrealized_pnl >= 0 ? "text-emerald-600" : "text-red-600"}`}>
                          {formatCurrency(h.unrealized_pnl)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </Card>

        <TradePanel quotes={quotes} onTraded={reloadAll} />
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <MarketList quotes={quotes} />
        <SipCalculator />
      </div>

      <div className="mt-6">
        <TradeHistory trades={trades} />
      </div>
    </div>
  );
}

function TradeHistory({ trades }) {
  return (
    <Card title="Trade history" subtitle="Your simulated paper orders, most recent first">
      {trades.loading && <Loading />}
      {trades.error && <ErrorState message={trades.error} onRetry={trades.reload} />}
      {trades.data && trades.data.length === 0 && (
        <EmptyState title="No trades yet" hint="Place a paper order above to see it here." icon="🧾" />
      )}
      {trades.data && trades.data.length > 0 && (
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-left text-xs uppercase text-slate-400">
              <tr>
                <th className="py-1">When</th>
                <th>Symbol</th>
                <th>Side</th>
                <th className="text-right">Qty</th>
                <th className="text-right">Price</th>
                <th className="text-right">Value</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {trades.data.map((t) => (
                <tr key={t.id}>
                  <td className="py-1.5 text-slate-500">{formatDateTime(t.timestamp)}</td>
                  <td className="font-medium text-slate-700">{t.symbol}</td>
                  <td>
                    <span
                      className={`chip ${
                        t.side === "buy"
                          ? "bg-emerald-50 text-emerald-700"
                          : "bg-red-50 text-red-700"
                      }`}
                    >
                      {t.side}
                    </span>
                  </td>
                  <td className="text-right">{t.quantity}</td>
                  <td className="text-right">{formatCurrency(t.price)}</td>
                  <td className="text-right font-medium text-slate-700">
                    {formatCurrency(t.price * t.quantity)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}

function TradePanel({ quotes, onTraded }) {
  const [form, setForm] = useState({ symbol: "", side: "buy", quantity: 1 });
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  const symbols = quotes.data || [];

  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  async function submit(e) {
    e.preventDefault();
    const symbol = form.symbol || symbols[0]?.symbol;
    if (!symbol) return;
    setBusy(true);
    try {
      await InvestmentAPI.trade({
        symbol,
        side: form.side,
        quantity: Number(form.quantity),
      });
      toast.success(`${form.side === "buy" ? "Bought" : "Sold"} ${form.quantity} ${symbol}.`);
      onTraded();
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title="Trade" subtitle="Paper orders at synthetic prices">
      <form onSubmit={submit} className="space-y-4">
        <Field label="Instrument">
          <select className="input" value={form.symbol} onChange={set("symbol")}>
            {symbols.map((q) => (
              <option key={q.symbol} value={q.symbol}>
                {q.symbol} · {formatCurrency(q.price)}
              </option>
            ))}
          </select>
        </Field>
        <div className="grid grid-cols-2 gap-4">
          <Field label="Side">
            <select className="input" value={form.side} onChange={set("side")}>
              <option value="buy">Buy</option>
              <option value="sell">Sell</option>
            </select>
          </Field>
          <Field label="Quantity">
            <input className="input" type="number" min="0.01" step="0.01" value={form.quantity} onChange={set("quantity")} />
          </Field>
        </div>
        <button className="btn-primary w-full" disabled={busy || symbols.length === 0}>
          {busy && <Spinner className="h-4 w-4" />} Place paper order
        </button>
      </form>
    </Card>
  );
}

function MarketList({ quotes }) {
  return (
    <Card title="Demo instruments" subtitle="Deterministic synthetic prices (stable within a day)">
      {quotes.loading && <Loading />}
      {quotes.error && <ErrorState message={quotes.error} onRetry={quotes.reload} />}
      {quotes.data && (
        <div className="divide-y divide-slate-100">
          {quotes.data.map((q) => (
            <div key={q.symbol} className="flex items-center justify-between py-2">
              <div>
                <div className="font-medium text-slate-700">{q.symbol}</div>
                <div className="text-xs text-slate-400">{q.name}</div>
              </div>
              <div className="font-semibold text-slate-900">{formatCurrency(q.price)}</div>
            </div>
          ))}
        </div>
      )}
    </Card>
  );
}

function SipCalculator() {
  const [form, setForm] = useState({ monthly: 5000, annual_return_pct: 9, years: 15 });
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  async function calc(e) {
    e.preventDefault();
    setBusy(true);
    try {
      setResult(
        await InvestmentAPI.sipCalculator({
          monthly: Number(form.monthly),
          annual_return_pct: Number(form.annual_return_pct),
          years: Number(form.years),
        })
      );
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title="SIP projection" subtitle="Illustrative compounding — not a forecast">
      <form onSubmit={calc} className="grid grid-cols-3 gap-3">
        <Field label="Monthly (₹)">
          <input className="input" type="number" min="1" value={form.monthly} onChange={set("monthly")} />
        </Field>
        <Field label="Return (%)">
          <input className="input" type="number" step="0.5" min="0" max="100" value={form.annual_return_pct} onChange={set("annual_return_pct")} />
        </Field>
        <Field label="Years">
          <input className="input" type="number" min="1" max="50" value={form.years} onChange={set("years")} />
        </Field>
        <div className="col-span-3">
          <button className="btn-primary" disabled={busy}>
            {busy && <Spinner className="h-4 w-4" />} Project
          </button>
        </div>
      </form>

      {result && (
        <div className="mt-4 rounded-lg bg-slate-50 p-4">
          <div className="flex items-end justify-between">
            <div>
              <div className="text-xs uppercase text-slate-400">Projected value</div>
              <div className="text-2xl font-bold text-brand-600">{formatCurrency(result.projected_value)}</div>
            </div>
            <div className="text-right">
              <div className="text-xs uppercase text-slate-400">Invested</div>
              <div className="font-semibold text-slate-700">{formatCurrency(result.invested)}</div>
            </div>
          </div>
          <p className="mt-3 text-xs text-slate-400">{result.disclaimer}</p>
        </div>
      )}
    </Card>
  );
}
