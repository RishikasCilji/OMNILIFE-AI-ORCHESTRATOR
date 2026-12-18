import { Navigate, useLocation } from "react-router-dom";
import { useAuth } from "../context/AuthContext.jsx";
import { Loading } from "./ui.jsx";

// Gates authenticated routes. Optionally restricts by role (e.g. reviewer/admin).
export default function ProtectedRoute({ children, roles }) {
  const { user, loading } = useAuth();
  const location = useLocation();

  if (loading) {
    return (
      <div className="flex h-screen items-center justify-center">
        <Loading label="Checking your session…" />
      </div>
    );
  }

  if (!user) {
    return <Navigate to="/login" state={{ from: location }} replace />;
  }

  if (roles && !roles.includes(user.role)) {
    return (
      <div className="mx-auto max-w-lg p-10 text-center">
        <h2 className="text-lg font-semibold text-slate-800">Not available for your role</h2>
        <p className="mt-2 text-sm text-slate-500">
          This area is limited to {roles.join(" / ")} accounts. You are signed in
          as <span className="font-medium">{user.role}</span>.
        </p>
      </div>
    );
  }

  return children;
}
