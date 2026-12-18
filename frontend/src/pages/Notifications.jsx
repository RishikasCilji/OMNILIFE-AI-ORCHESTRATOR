import { NotificationsAPI } from "../api/endpoints.js";
import { useApi } from "../hooks/useApi.js";
import { errorMessage } from "../api/client.js";
import { useToast } from "../context/ToastContext.jsx";
import {
  Badge,
  Card,
  EmptyState,
  ErrorState,
  Loading,
  PageHeader,
} from "../components/ui.jsx";
import { formatDateTime, titleCase } from "../lib/format.js";

const LEVEL_TONE = { info: "blue", success: "green", warning: "amber", alert: "red", error: "red" };

export default function Notifications() {
  const { data, loading, error, reload } = useApi(() => NotificationsAPI.list(false), []);
  const toast = useToast();

  async function run(fn, msg) {
    try {
      await fn();
      if (msg) toast.success(msg);
      reload();
    } catch (err) {
      toast.error(errorMessage(err));
    }
  }

  return (
    <div>
      <PageHeader
        title="Notifications"
        subtitle="Alerts raised by your agents (renewals, cashflow risks, new matches)."
        actions={
          <button className="btn-ghost" onClick={() => run(() => NotificationsAPI.readAll(), "All marked read.")}>
            Mark all read
          </button>
        }
      />

      {loading && <Loading />}
      {error && <ErrorState message={error} onRetry={reload} />}
      {data && data.length === 0 && (
        <EmptyState title="You're all caught up" hint="No active notifications." icon="🔔" />
      )}
      {data && data.length > 0 && (
        <div className="space-y-2">
          {data.map((n) => (
            <Card key={n.id} className={n.read ? "opacity-70" : ""}>
              <div className="flex items-start justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2">
                    <Badge tone={LEVEL_TONE[n.level] || "slate"}>{titleCase(n.level)}</Badge>
                    {n.category && <span className="text-xs text-slate-400">{titleCase(n.category)}</span>}
                    {!n.read && <span className="h-2 w-2 rounded-full bg-brand-500" />}
                  </div>
                  <h3 className="mt-1 font-semibold text-slate-800">{n.title}</h3>
                  <p className="text-sm text-slate-600">{n.message}</p>
                  <p className="mt-1 text-xs text-slate-400">{formatDateTime(n.created_at)}</p>
                </div>
                <div className="flex shrink-0 gap-1">
                  {!n.read && (
                    <button className="btn-ghost px-2 py-1 text-xs" onClick={() => run(() => NotificationsAPI.read(n.id))}>
                      Read
                    </button>
                  )}
                  <button className="btn-ghost px-2 py-1 text-xs" onClick={() => run(() => NotificationsAPI.dismiss(n.id))}>
                    Dismiss
                  </button>
                </div>
              </div>
            </Card>
          ))}
        </div>
      )}
    </div>
  );
}
