import { useState } from "react";
import { LoansAPI } from "../api/endpoints.js";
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
  StatusBadge,
} from "../components/ui.jsx";
import { AnalyzeButton } from "./Banking.jsx";
import { formatCurrency, formatDate, titleCase } from "../lib/format.js";

const LOAN_TYPES = ["personal", "home", "auto", "education", "business", "agriculture"];

export default function Lending() {
  const loans = useApi(() => LoansAPI.list(), []);

  return (
    <div>
      <PageHeader
        title="Lending & EMI"
        subtitle="A deterministic EMI calculator and your synthetic loan book — the LLM never does the math."
        actions={<AnalyzeButton run={() => LoansAPI.analyze()} />}
      />

      <div className="grid gap-6 lg:grid-cols-2">
        <EmiCalculator />
        <CreateLoan onCreated={loans.reload} />
      </div>

      <Card title="Your loans" className="mt-6">
        {loans.loading && <Loading />}
        {loans.error && <ErrorState message={loans.error} onRetry={loans.reload} />}
        {loans.data && loans.data.length === 0 && (
          <EmptyState title="No loans yet" hint="Add a loan above to see EMI and repayment analysis." icon="💳" />
        )}
        {loans.data && loans.data.length > 0 && (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-left text-xs uppercase text-slate-400">
                <tr>
                  <th className="py-2">Type</th>
                  <th className="text-right">Principal</th>
                  <th className="text-right">Rate</th>
                  <th className="text-right">Tenure</th>
                  <th className="text-right">EMI</th>
                  <th>Start</th>
                  <th>Status</th>
                  <th></th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {loans.data.map((l) => (
                  <LoanRow key={l.id} loan={l} />
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}

function LoanRow({ loan }) {
  const [open, setOpen] = useState(false);
  const [analysis, setAnalysis] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  async function toggle() {
    const next = !open;
    setOpen(next);
    if (next && !analysis && !busy) {
      setBusy(true);
      setError(null);
      try {
        setAnalysis(await LoansAPI.analysis(loan.id));
      } catch (err) {
        setError(errorMessage(err));
      } finally {
        setBusy(false);
      }
    }
  }

  return (
    <>
      <tr>
        <td className="py-2 font-medium text-slate-700">{titleCase(loan.loan_type)}</td>
        <td className="text-right">{formatCurrency(loan.principal)}</td>
        <td className="text-right">{loan.interest_rate}%</td>
        <td className="text-right">{loan.tenure_months} mo</td>
        <td className="text-right font-semibold text-slate-900">{formatCurrency(loan.emi)}</td>
        <td className="text-slate-500">{formatDate(loan.start_date)}</td>
        <td><StatusBadge status={loan.status} /></td>
        <td className="text-right">
          <button
            type="button"
            onClick={toggle}
            className="text-xs font-medium text-brand-600 hover:text-brand-700"
            aria-expanded={open}
          >
            {open ? "Hide options" : "Repayment options"}
          </button>
        </td>
      </tr>
      {open && (
        <tr>
          <td colSpan={8} className="bg-slate-50 px-4 py-4">
            {busy && <Loading />}
            {error && <ErrorState message={error} onRetry={toggle} />}
            {analysis && <RepaymentOptions analysis={analysis} />}
          </td>
        </tr>
      )}
    </>
  );
}

function RepaymentOptions({ analysis }) {
  const { amortization, repayment_options: options, schedule } = analysis;
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-4">
        <Metric label="Monthly EMI" value={formatCurrency(amortization.emi)} />
        <Metric label="Total interest" value={formatCurrency(amortization.total_interest)} tone="text-red-600" />
        <Metric label="Total payment" value={formatCurrency(amortization.total_payment)} />
        <Metric
          label="Installments paid"
          value={`${schedule.paid} / ${schedule.total_installments}`}
        />
      </div>

      <div>
        <div className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
          What-if strategies (deterministic simulation — not an offer of credit)
        </div>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {options.alternatives.map((alt, i) => (
            <div key={i} className="rounded-lg border border-slate-200 bg-white p-3 text-sm">
              <div className="font-medium text-slate-800">{alt.label}</div>
              <dl className="mt-2 space-y-1 text-xs text-slate-600">
                <Line label="Monthly payment" value={formatCurrency(alt.monthly_payment)} />
                {alt.type === "extra_emi" && (
                  <Line label="Months saved" value={`${alt.months_saved} mo`} />
                )}
                {alt.type === "rate_reduction" && (
                  <Line label="EMI reduction" value={formatCurrency(alt.emi_reduction)} />
                )}
                <Line
                  label="Interest saved"
                  value={formatCurrency(alt.interest_saved)}
                  tone="text-emerald-600 font-semibold"
                />
              </dl>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}

function Metric({ label, value, tone = "text-slate-900" }) {
  return (
    <div>
      <div className="text-xs uppercase text-slate-400">{label}</div>
      <div className={`text-base font-bold ${tone}`}>{value}</div>
    </div>
  );
}

function Line({ label, value, tone = "text-slate-800 font-medium" }) {
  return (
    <div className="flex items-center justify-between gap-4">
      <dt className="text-slate-500">{label}</dt>
      <dd className={tone}>{value}</dd>
    </div>
  );
}

function EmiCalculator() {
  const [form, setForm] = useState({ principal: 500000, annual_rate: 11.5, tenure_months: 60 });
  const [result, setResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  async function calc(e) {
    e.preventDefault();
    setBusy(true);
    try {
      setResult(
        await LoansAPI.emiCalculator({
          principal: Number(form.principal),
          annual_rate: Number(form.annual_rate),
          tenure_months: Number(form.tenure_months),
        })
      );
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title="EMI calculator" subtitle="Reducing-balance formula (deterministic)">
      <form onSubmit={calc} className="space-y-4">
        <Field label="Principal (₹)">
          <input className="input" type="number" min="1" value={form.principal} onChange={set("principal")} />
        </Field>
        <Field label="Annual interest rate (%)">
          <input className="input" type="number" step="0.1" min="0" max="100" value={form.annual_rate} onChange={set("annual_rate")} />
        </Field>
        <Field label="Tenure (months)">
          <input className="input" type="number" min="1" max="600" value={form.tenure_months} onChange={set("tenure_months")} />
        </Field>
        <button className="btn-primary" disabled={busy}>
          {busy && <Spinner className="h-4 w-4" />} Calculate
        </button>
      </form>

      {result && (
        <div className="mt-4 grid grid-cols-2 gap-3 rounded-lg bg-slate-50 p-4 text-sm">
          <div>
            <div className="text-xs uppercase text-slate-400">Monthly EMI</div>
            <div className="text-xl font-bold text-brand-600">{formatCurrency(result.emi)}</div>
          </div>
          <div>
            <div className="text-xs uppercase text-slate-400">Total interest</div>
            <div className="text-xl font-bold text-red-600">{formatCurrency(result.total_interest)}</div>
          </div>
          <div>
            <div className="text-xs uppercase text-slate-400">Total payment</div>
            <div className="font-semibold text-slate-800">{formatCurrency(result.total_payment)}</div>
          </div>
          <div>
            <div className="text-xs uppercase text-slate-400">Tenure</div>
            <div className="font-semibold text-slate-800">{result.tenure_months} months</div>
          </div>
        </div>
      )}
    </Card>
  );
}

function CreateLoan({ onCreated }) {
  const [form, setForm] = useState({ loan_type: "personal", principal: 300000, interest_rate: 12, tenure_months: 36 });
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    try {
      await LoansAPI.create({
        loan_type: form.loan_type,
        principal: Number(form.principal),
        interest_rate: Number(form.interest_rate),
        tenure_months: Number(form.tenure_months),
      });
      toast.success("Loan added to your synthetic loan book.");
      onCreated();
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title="Add a loan" subtitle="Adds to your synthetic loan book (no real lending)">
      <form onSubmit={submit} className="space-y-4">
        <Field label="Loan type">
          <select className="input" value={form.loan_type} onChange={set("loan_type")}>
            {LOAN_TYPES.map((t) => (
              <option key={t} value={t}>{titleCase(t)}</option>
            ))}
          </select>
        </Field>
        <Field label="Principal (₹)">
          <input className="input" type="number" min="1" value={form.principal} onChange={set("principal")} />
        </Field>
        <div className="grid grid-cols-2 gap-4">
          <Field label="Rate (%)">
            <input className="input" type="number" step="0.1" min="0" max="100" value={form.interest_rate} onChange={set("interest_rate")} />
          </Field>
          <Field label="Tenure (months)">
            <input className="input" type="number" min="1" max="600" value={form.tenure_months} onChange={set("tenure_months")} />
          </Field>
        </div>
        <button className="btn-ghost" disabled={busy}>
          {busy && <Spinner className="h-4 w-4" />} Add loan
        </button>
      </form>
    </Card>
  );
}
