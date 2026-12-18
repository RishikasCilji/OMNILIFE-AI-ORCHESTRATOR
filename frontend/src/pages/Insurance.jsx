import { useState } from "react";
import { InsuranceAPI } from "../api/endpoints.js";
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
import { formatCurrency, formatDate, titleCase } from "../lib/format.js";

const POLICY_TYPES = ["term_life", "health", "vehicle", "home", "accident", "travel"];

export default function Insurance() {
  const policies = useApi(() => InsuranceAPI.list(), []);
  const total = (policies.data || []).reduce((s, p) => s + (p.coverage_amount || 0), 0);
  const premium = (policies.data || []).reduce((s, p) => s + (p.premium || 0), 0);

  return (
    <div>
      <PageHeader
        title="Insurance"
        subtitle="Track synthetic policies and gaps. This never buys or sells real insurance."
        actions={<AnalyzeButton run={() => InsuranceAPI.analyze()} />}
      />

      <div className="grid grid-cols-2 gap-4 lg:grid-cols-3">
        <StatCard label="Policies" value={(policies.data || []).length} tone="brand" />
        <StatCard label="Total coverage" value={formatCurrency(total)} />
        <StatCard label="Annual premium" value={formatCurrency(premium)} />
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <Card title="Your policies">
            {policies.loading && <Loading />}
            {policies.error && <ErrorState message={policies.error} onRetry={policies.reload} />}
            {policies.data && policies.data.length === 0 && (
              <EmptyState title="No policies" hint="Add a policy to let the insurance agent spot coverage gaps." icon="🛡️" />
            )}
            {policies.data && policies.data.length > 0 && (
              <div className="space-y-3">
                {policies.data.map((p) => (
                  <PolicyRow key={p.id} policy={p} onRemoved={policies.reload} />
                ))}
              </div>
            )}
          </Card>
        </div>
        <AddPolicy onAdded={policies.reload} />
      </div>
    </div>
  );
}

function PolicyRow({ policy, onRemoved }) {
  const [busy, setBusy] = useState(false);
  const toast = useToast();

  async function remove() {
    setBusy(true);
    try {
      await InsuranceAPI.remove(policy.id);
      toast.success("Policy removed.");
      onRemoved();
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="flex items-center justify-between rounded-lg border border-slate-200 p-3">
      <div>
        <div className="font-medium text-slate-800">{titleCase(policy.policy_type)}</div>
        <div className="text-xs text-slate-500">
          {policy.provider || "Demo provider"} · renews {formatDate(policy.renewal_date)}
        </div>
      </div>
      <div className="flex items-center gap-4">
        <div className="text-right">
          <div className="text-sm font-semibold text-slate-900">{formatCurrency(policy.coverage_amount)}</div>
          <div className="text-xs text-slate-400">{formatCurrency(policy.premium)}/yr</div>
        </div>
        <button className="btn-danger px-2 py-1 text-xs" onClick={remove} disabled={busy}>
          {busy ? "…" : "Remove"}
        </button>
      </div>
    </div>
  );
}

function AddPolicy({ onAdded }) {
  const [form, setForm] = useState({
    policy_type: "term_life",
    coverage_amount: 1000000,
    premium: 12000,
    provider: "DemoLife Insurer",
    renewal_date: "",
  });
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    try {
      await InsuranceAPI.create({
        policy_type: form.policy_type,
        coverage_amount: Number(form.coverage_amount),
        premium: Number(form.premium),
        provider: form.provider || null,
        renewal_date: form.renewal_date || null,
      });
      toast.success("Policy added.");
      onAdded();
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title="Add a policy">
      <form onSubmit={submit} className="space-y-4">
        <Field label="Policy type">
          <select className="input" value={form.policy_type} onChange={set("policy_type")}>
            {POLICY_TYPES.map((t) => (
              <option key={t} value={t}>{titleCase(t)}</option>
            ))}
          </select>
        </Field>
        <Field label="Coverage amount (₹)">
          <input className="input" type="number" min="0" value={form.coverage_amount} onChange={set("coverage_amount")} />
        </Field>
        <Field label="Annual premium (₹)">
          <input className="input" type="number" min="0" value={form.premium} onChange={set("premium")} />
        </Field>
        <Field label="Provider">
          <input className="input" value={form.provider} onChange={set("provider")} />
        </Field>
        <Field label="Renewal date">
          <input className="input" type="date" value={form.renewal_date} onChange={set("renewal_date")} />
        </Field>
        <button className="btn-primary w-full" disabled={busy}>
          {busy && <Spinner className="h-4 w-4" />} Add policy
        </button>
      </form>
    </Card>
  );
}
