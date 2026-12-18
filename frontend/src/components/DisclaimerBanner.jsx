// Persistent reminder that this is an educational prototype. The exact text
// mirrors the backend DISCLAIMER so the message is consistent everywhere.
export default function DisclaimerBanner({ compact = false }) {
  if (compact) {
    return (
      <p className="text-xs text-slate-400">
        Educational prototype — general information only, not financial, legal,
        investment, tax, or insurance advice. No real accounts or money.
      </p>
    );
  }
  return (
    <div className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 px-4 py-2 text-xs text-amber-800">
      <span aria-hidden className="mt-0.5">⚠️</span>
      <p>
        <strong>Educational prototype.</strong> All outputs are general
        information for demonstration only — <em>not</em> financial, legal,
        investment, tax, or insurance advice. No real bank accounts, trading,
        insurance purchases, or government submissions are involved; all data is
        synthetic.
      </p>
    </div>
  );
}
