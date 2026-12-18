import { titleCase } from "../lib/format.js";

// ---- layout / headings ----------------------------------------------------

export function PageHeader({ title, subtitle, actions }) {
  return (
    <div className="mb-6 flex flex-wrap items-start justify-between gap-3">
      <div>
        <h1 className="text-2xl font-bold text-slate-900">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-slate-500">{subtitle}</p>}
      </div>
      {actions && <div className="flex items-center gap-2">{actions}</div>}
    </div>
  );
}

export function Card({ title, subtitle, actions, children, className = "" }) {
  return (
    <section className={`card ${className}`}>
      {(title || actions) && (
        <div className="flex items-center justify-between border-b border-slate-100 px-5 py-3">
          <div>
            {title && <h2 className="font-semibold text-slate-800">{title}</h2>}
            {subtitle && <p className="text-xs text-slate-500">{subtitle}</p>}
          </div>
          {actions}
        </div>
      )}
      <div className="card-pad">{children}</div>
    </section>
  );
}

export function StatCard({ label, value, hint, tone = "default" }) {
  const tones = {
    default: "text-slate-900",
    positive: "text-emerald-600",
    negative: "text-red-600",
    brand: "text-brand-600",
  };
  return (
    <div className="card card-pad">
      <div className="text-xs font-semibold uppercase tracking-wide text-slate-500">
        {label}
      </div>
      <div className={`mt-1 text-2xl font-bold ${tones[tone] || tones.default}`}>
        {value}
      </div>
      {hint && <div className="mt-1 text-xs text-slate-400">{hint}</div>}
    </div>
  );
}

export function Section({ title, children }) {
  return (
    <div className="mb-6">
      {title && (
        <h3 className="mb-2 text-sm font-semibold uppercase tracking-wide text-slate-500">
          {title}
        </h3>
      )}
      {children}
    </div>
  );
}

// ---- feedback states ------------------------------------------------------

export function Spinner({ className = "h-5 w-5" }) {
  return (
    <svg className={`animate-spin text-brand-600 ${className}`} viewBox="0 0 24 24" fill="none">
      <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" />
      <path
        className="opacity-75"
        fill="currentColor"
        d="M4 12a8 8 0 018-8v4a4 4 0 00-4 4H4z"
      />
    </svg>
  );
}

export function Loading({ label = "Loading…" }) {
  return (
    <div className="flex items-center gap-3 py-10 text-sm text-slate-500">
      <Spinner /> {label}
    </div>
  );
}

export function ErrorState({ message, onRetry }) {
  return (
    <div className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-700">
      <p className="font-medium">Could not load this section.</p>
      <p className="mt-1 text-red-600">{message}</p>
      {onRetry && (
        <button className="btn-ghost mt-3" onClick={onRetry}>
          Try again
        </button>
      )}
    </div>
  );
}

export function EmptyState({ title = "Nothing here yet", hint, icon = "📭" }) {
  return (
    <div className="flex flex-col items-center justify-center rounded-lg border border-dashed border-slate-200 py-10 text-center">
      <div className="text-3xl">{icon}</div>
      <p className="mt-2 font-medium text-slate-700">{title}</p>
      {hint && <p className="mt-1 max-w-sm text-sm text-slate-400">{hint}</p>}
    </div>
  );
}

// ---- small primitives -----------------------------------------------------

export function Badge({ children, tone = "slate" }) {
  const tones = {
    slate: "bg-slate-100 text-slate-700",
    green: "bg-emerald-100 text-emerald-700",
    red: "bg-red-100 text-red-700",
    amber: "bg-amber-100 text-amber-700",
    blue: "bg-brand-100 text-brand-700",
    purple: "bg-purple-100 text-purple-700",
  };
  return <span className={`chip ${tones[tone] || tones.slate}`}>{children}</span>;
}

const SEVERITY_TONE = {
  info: "blue",
  low: "slate",
  medium: "amber",
  warning: "amber",
  high: "red",
  critical: "red",
  positive: "green",
};

export function SeverityBadge({ severity }) {
  return <Badge tone={SEVERITY_TONE[severity] || "slate"}>{titleCase(severity)}</Badge>;
}

const STATUS_TONE = {
  active: "blue",
  completed: "green",
  approved: "green",
  rejected: "red",
  dismissed: "slate",
  reviewed: "purple",
  error: "red",
  insufficient_data: "amber",
  pending: "amber",
};

export function StatusBadge({ status }) {
  return <Badge tone={STATUS_TONE[status] || "slate"}>{titleCase(status)}</Badge>;
}

// Confidence as a labelled progress bar (0..1).
export function ConfidenceBar({ value = 0, band }) {
  const pct = Math.max(0, Math.min(100, Math.round(value * 100)));
  const color =
    pct >= 70 ? "bg-emerald-500" : pct >= 40 ? "bg-amber-500" : "bg-red-500";
  return (
    <div>
      <div className="mb-1 flex items-center justify-between text-xs text-slate-500">
        <span>Confidence{band ? ` · ${titleCase(band)}` : ""}</span>
        <span className="font-semibold text-slate-700">{pct}%</span>
      </div>
      <div className="h-2 w-full overflow-hidden rounded-full bg-slate-100">
        <div className={`h-full ${color}`} style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

export function Toggle({ checked, onChange, disabled }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      disabled={disabled}
      onClick={() => onChange(!checked)}
      className={`relative inline-flex h-6 w-11 items-center rounded-full transition disabled:opacity-50 ${
        checked ? "bg-brand-600" : "bg-slate-300"
      }`}
    >
      <span
        className={`inline-block h-5 w-5 transform rounded-full bg-white shadow transition ${
          checked ? "translate-x-5" : "translate-x-1"
        }`}
      />
    </button>
  );
}

export function Field({ label, children, hint }) {
  return (
    <label className="block">
      <span className="label">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-xs text-slate-400">{hint}</span>}
    </label>
  );
}
