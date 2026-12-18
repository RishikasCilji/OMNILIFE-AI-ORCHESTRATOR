import { RecommendationsAPI } from "../api/endpoints.js";
import { useApi } from "../hooks/useApi.js";
import { EmptyState, ErrorState, Loading, PageHeader } from "../components/ui.jsx";
import { RecCard } from "./Recommendations.jsx";

// Reviewer/admin-only queue of recommendations flagged for human review.
export default function ReviewQueue() {
  const { data, loading, error, reload } = useApi(() => RecommendationsAPI.pendingReview(), []);

  return (
    <div>
      <PageHeader
        title="Review queue"
        subtitle="High-impact recommendations awaiting a human decision. Approve, reject, or mark reviewed."
      />
      {loading && <Loading />}
      {error && <ErrorState message={error} onRetry={reload} />}
      {data && data.length === 0 && (
        <EmptyState title="Queue is clear" hint="Nothing is awaiting review right now." icon="✅" />
      )}
      {data && data.length > 0 && (
        <div className="space-y-3">
          {data.map((r) => (
            <RecCard key={r.id} rec={r} onChange={reload} reviewer />
          ))}
        </div>
      )}
    </div>
  );
}
