import { useEffect, useState } from "react";
import { ProfileAPI } from "../api/endpoints.js";
import { useApi } from "../hooks/useApi.js";
import { errorMessage } from "../api/client.js";
import { useToast } from "../context/ToastContext.jsx";
import {
  Card,
  ErrorState,
  Field,
  Loading,
  PageHeader,
  Spinner,
  Toggle,
} from "../components/ui.jsx";

const STATES = [
  "Andhra Pradesh", "Assam", "Bihar", "Delhi", "Gujarat", "Karnataka",
  "Kerala", "Madhya Pradesh", "Maharashtra", "Punjab", "Rajasthan",
  "Tamil Nadu", "Telangana", "Uttar Pradesh", "West Bengal",
];
const EMPLOYMENT = ["salaried", "self_employed", "gig", "student", "retired", "homemaker", "unemployed"];
const CATEGORIES = ["general", "obc", "sc", "st"];
const FLAGS = [
  ["student_status", "Student"],
  ["farmer", "Farmer"],
  ["gig_worker", "Gig / informal worker"],
  ["business_owner", "Business owner"],
  ["disability_status", "Person with disability"],
];

export default function Profile() {
  const { data, loading, error, reload } = useApi(() => ProfileAPI.get(), []);
  const [fin, setFin] = useState(null);
  const toast = useToast();

  useEffect(() => {
    ProfileAPI.getFinancial().then(setFin).catch(() => setFin(null));
  }, []);

  if (loading) return <Loading />;
  if (error) return <ErrorState message={error} onRetry={reload} />;

  return (
    <div>
      <PageHeader
        title="Profile"
        subtitle="These attributes drive scheme eligibility and agent analysis. Exact age is stored as a coarse range for matching."
      />
      <div className="grid gap-6 lg:grid-cols-2">
        <ProfileForm initial={data} onSaved={reload} toast={toast} />
        <FinancialForm initial={fin} onSaved={(v) => setFin(v)} toast={toast} />
      </div>
    </div>
  );
}

function initialOccupations(initial) {
  if (Array.isArray(initial?.occupations) && initial.occupations.length) {
    return [...initial.occupations];
  }
  if (initial?.occupation) return [initial.occupation];
  return [""];
}

function ProfileForm({ initial, onSaved, toast }) {
  const [form, setForm] = useState(() => ({
    age: initial.age ?? "",
    gender: initial.gender ?? "",
    employment_type: initial.employment_type ?? "",
    annual_income: initial.annual_income ?? "",
    state: initial.state ?? "",
    family_size: initial.family_size ?? "",
    dependents: initial.dependents ?? "",
    social_category: initial.social_category ?? "",
    student_status: !!initial.student_status,
    farmer: !!initial.farmer,
    gig_worker: !!initial.gig_worker,
    business_owner: !!initial.business_owner,
    disability_status: !!initial.disability_status,
  }));
  const [occupations, setOccupations] = useState(() => initialOccupations(initial));
  const [busy, setBusy] = useState(false);
  // Provenance of the saved profile: which values came from a confirmed document.
  const sources = initial.field_sources || {};
  const source = sources.occupations || sources.occupation || {};

  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const setFlag = (k) => (v) => setForm((f) => ({ ...f, [k]: v }));

  // A repeated occupation (case/spacing-insensitive) would double-count nothing
  // but is confusing, so mark it and refuse to save it.
  const normalized = (v) => v.trim().replace(/\s+/g, " ");
  const duplicateIndexes = new Set();
  const seen = new Map();
  occupations.forEach((occ, i) => {
    const key = normalized(occ).toLowerCase();
    if (!key) return;
    if (seen.has(key)) duplicateIndexes.add(i);
    else seen.set(key, i);
  });

  const setOccupation = (i) => (e) =>
    setOccupations((list) => list.map((o, idx) => (idx === i ? e.target.value : o)));
  const addOccupation = () => setOccupations((list) => [...list, ""]);
  const removeOccupation = (i) =>
    setOccupations((list) => (list.length <= 1 ? [""] : list.filter((_, idx) => idx !== i)));

  async function save(e) {
    e.preventDefault();
    if (duplicateIndexes.size > 0) {
      toast.error("Remove the duplicate occupation entries before saving.");
      return;
    }
    setBusy(true);
    const payload = {
      ...form,
      age: form.age === "" ? null : Number(form.age),
      annual_income: form.annual_income === "" ? null : Number(form.annual_income),
      family_size: form.family_size === "" ? null : Number(form.family_size),
      dependents: form.dependents === "" ? null : Number(form.dependents),
      gender: form.gender || null,
      occupations: occupations.map(normalized).filter(Boolean),
      employment_type: form.employment_type || null,
      state: form.state || null,
      social_category: form.social_category || null,
    };
    try {
      await ProfileAPI.update(payload);
      toast.success("Profile saved. Scheme matches will use the updated occupations.");
      onSaved();
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title="Personal & demographic">
      <form onSubmit={save} className="space-y-4">
        <div className="grid grid-cols-2 gap-4">
          <Field label="Age">
            <input className="input" type="number" min="0" max="120" value={form.age} onChange={set("age")} />
          </Field>
          <Field label="Gender">
            <select className="input" value={form.gender} onChange={set("gender")}>
              <option value="">—</option>
              <option value="male">Male</option>
              <option value="female">Female</option>
              <option value="other">Other</option>
            </select>
          </Field>
          <Field label="Employment type">
            <select className="input" value={form.employment_type} onChange={set("employment_type")}>
              <option value="">—</option>
              {EMPLOYMENT.map((e) => (
                <option key={e} value={e}>{e.replace("_", " ")}</option>
              ))}
            </select>
          </Field>
          <Field label="Annual income (₹)">
            <input className="input" type="number" min="0" value={form.annual_income} onChange={set("annual_income")} />
          </Field>
          <Field label="State">
            <select className="input" value={form.state} onChange={set("state")}>
              <option value="">—</option>
              {STATES.map((s) => (
                <option key={s} value={s}>{s}</option>
              ))}
            </select>
          </Field>
          <Field label="Family size">
            <input className="input" type="number" min="0" value={form.family_size} onChange={set("family_size")} />
          </Field>
          <Field label="Dependents">
            <input className="input" type="number" min="0" value={form.dependents} onChange={set("dependents")} />
          </Field>
          <Field label="Social category">
            <select className="input" value={form.social_category} onChange={set("social_category")}>
              <option value="">—</option>
              {CATEGORIES.map((c) => (
                <option key={c} value={c}>{c.toUpperCase()}</option>
              ))}
            </select>
          </Field>
        </div>

        <Field label="Occupations" hint="Add every occupation you hold — e.g. a student who also freelances.">
          <div className="space-y-2">
            {occupations.map((occ, i) => (
              <div key={i} className="flex gap-2">
                <input
                  className="input flex-1"
                  value={occ}
                  placeholder="e.g. student, freelancer, farmer…"
                  onChange={setOccupation(i)}
                />
                <button
                  type="button"
                  className="btn-ghost px-2 text-slate-400 hover:text-red-500"
                  onClick={() => removeOccupation(i)}
                  aria-label="Remove occupation"
                >
                  ✕
                </button>
              </div>
            ))}
            {duplicateIndexes.size > 0 && (
              <p className="text-xs text-red-600">
                Duplicate occupation entries — edit or remove the repeats before saving.
              </p>
            )}
            <button type="button" className="btn-ghost text-xs" onClick={addOccupation}>
              + Add occupation
            </button>
          </div>
        </Field>

        <div className="space-y-2 rounded-lg border border-slate-200 p-3">
          {FLAGS.map(([key, label]) => (
            <div key={key} className="flex items-center justify-between">
              <span className="text-sm text-slate-600">
                {label}
                {source?.source === "document" && (
                  <span className="ml-1 text-[10px] text-slate-400">(from a document)</span>
                )}
              </span>
              <Toggle checked={form[key]} onChange={setFlag(key)} />
            </div>
          ))}
          <p className="pt-1 text-[11px] text-slate-400">
            Each toggle is your own statement. Turning one off removes that category from scheme
            matching; occupations you entered are matched independently.
          </p>
        </div>

        <button className="btn-primary" disabled={busy}>
          {busy && <Spinner className="h-4 w-4" />} Save profile
        </button>
      </form>
    </Card>
  );
}

function FinancialForm({ initial, onSaved, toast }) {
  const [form, setForm] = useState(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (initial)
      setForm({
        monthly_income_estimate: initial.monthly_income_estimate ?? "",
        monthly_expense_estimate: initial.monthly_expense_estimate ?? "",
        emergency_fund: initial.emergency_fund ?? "",
        current_balance: initial.current_balance ?? "",
        income_frequency: initial.income_frequency ?? "regular",
      });
  }, [initial]);

  if (!form) return <Card title="Financial profile"><Loading /></Card>;

  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value }));

  async function save(e) {
    e.preventDefault();
    setBusy(true);
    try {
      const saved = await ProfileAPI.updateFinancial({
        monthly_income_estimate: Number(form.monthly_income_estimate) || 0,
        monthly_expense_estimate: Number(form.monthly_expense_estimate) || 0,
        emergency_fund: Number(form.emergency_fund) || 0,
        current_balance: Number(form.current_balance) || 0,
        income_frequency: form.income_frequency,
      });
      toast.success("Financial profile saved.");
      onSaved(saved);
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card title="Financial profile" subtitle="Estimates the banking agent refines from your transactions.">
      <form onSubmit={save} className="space-y-4">
        <Field label="Monthly income estimate (₹)">
          <input className="input" type="number" min="0" value={form.monthly_income_estimate} onChange={set("monthly_income_estimate")} />
        </Field>
        <Field label="Monthly expense estimate (₹)">
          <input className="input" type="number" min="0" value={form.monthly_expense_estimate} onChange={set("monthly_expense_estimate")} />
        </Field>
        <Field label="Emergency fund (₹)">
          <input className="input" type="number" min="0" value={form.emergency_fund} onChange={set("emergency_fund")} />
        </Field>
        <Field label="Current balance (₹)">
          <input className="input" type="number" min="0" value={form.current_balance} onChange={set("current_balance")} />
        </Field>
        <Field label="Income frequency">
          <select className="input" value={form.income_frequency} onChange={set("income_frequency")}>
            <option value="regular">Regular</option>
            <option value="irregular">Irregular</option>
          </select>
        </Field>
        <button className="btn-primary" disabled={busy}>
          {busy && <Spinner className="h-4 w-4" />} Save financial profile
        </button>
      </form>
    </Card>
  );
}
