import { useEffect, useState } from "react";
import { ConsentAPI } from "../api/endpoints.js";
import { errorMessage } from "../api/client.js";
import { useToast } from "../context/ToastContext.jsx";
import {
  Card,
  ErrorState,
  Loading,
  PageHeader,
  Toggle,
} from "../components/ui.jsx";

export default function Consent() {
  const [purposes, setPurposes] = useState(null);
  const [granted, setGranted] = useState({});
  const [error, setError] = useState(null);
  const [saving, setSaving] = useState(null);
  const toast = useToast();

  async function load() {
    setError(null);
    try {
      const [purposeList, consents] = await Promise.all([
        ConsentAPI.purposes(),
        ConsentAPI.list(),
      ]);
      setPurposes(purposeList);
      const map = {};
      consents.forEach((c) => {
        map[c.purpose] = c.granted;
      });
      setGranted(map);
    } catch (err) {
      setError(errorMessage(err));
    }
  }

  useEffect(() => {
    load();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function toggle(key, value) {
    setSaving(key);
    setGranted((g) => ({ ...g, [key]: value })); // optimistic
    try {
      await ConsentAPI.set(key, value);
      toast.success(value ? "Consent granted." : "Consent withdrawn.");
    } catch (err) {
      setGranted((g) => ({ ...g, [key]: !value })); // revert
      toast.error(errorMessage(err));
    } finally {
      setSaving(null);
    }
  }

  if (error) return <ErrorState message={error} onRetry={load} />;
  if (!purposes) return <Loading />;

  return (
    <div>
      <PageHeader
        title="Consent"
        subtitle="Explicit, purpose-scoped, and revocable at any time. Nothing is processed without your agreement."
      />

      <Card>
        <div className="divide-y divide-slate-100">
          {purposes.map((p) => (
            <div key={p.key} className="flex items-center justify-between gap-4 py-4 first:pt-0 last:pb-0">
              <div>
                <div className="font-medium text-slate-800">{p.label}</div>
                <div className="text-xs text-slate-400">Purpose key: {p.key}</div>
              </div>
              <Toggle
                checked={!!granted[p.key]}
                disabled={saving === p.key}
                onChange={(v) => toggle(p.key, v)}
              />
            </div>
          ))}
        </div>
      </Card>

      <div className="mt-4 rounded-lg border border-slate-200 bg-white p-4 text-sm text-slate-600">
        <p className="font-medium text-slate-800">How consent is used</p>
        <ul className="mt-2 list-disc space-y-1 pl-5">
          <li><strong>Document processing</strong> is blocked entirely until you grant that specific consent.</li>
          <li>Withdrawing consent takes effect immediately for future processing.</li>
          <li>Every consent change is written to your audit trail.</li>
        </ul>
      </div>
    </div>
  );
}
