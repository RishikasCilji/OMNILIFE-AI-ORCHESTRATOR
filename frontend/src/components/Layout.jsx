import { useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext.jsx";
import DisclaimerBanner from "./DisclaimerBanner.jsx";

const NAV = [
  { to: "/", label: "Dashboard", icon: "🏠", end: true },
  { to: "/profile", label: "Profile", icon: "👤" },
  { section: "Financial agents" },
  { to: "/banking", label: "Banking", icon: "🏦" },
  { to: "/lending", label: "Lending & EMI", icon: "💳" },
  { to: "/investments", label: "Investments", icon: "📈" },
  { to: "/insurance", label: "Insurance", icon: "🛡️" },
  { to: "/schemes", label: "Govt Schemes", icon: "🏛️" },
  { section: "Privacy & activity" },
  { to: "/documents", label: "Documents / KYC", icon: "📄" },
  { to: "/recommendations", label: "Recommendations", icon: "💡" },
  { to: "/review", label: "Review Queue", icon: "🧑‍⚖️", roles: ["reviewer", "admin"] },
  { to: "/notifications", label: "Notifications", icon: "🔔" },
  { to: "/audit", label: "Privacy & Audit", icon: "🔍" },
  { to: "/consent", label: "Consent", icon: "✅" },
  { to: "/settings", label: "Settings", icon: "⚙️" },
];

function Brand() {
  return (
    <div className="flex items-center gap-2 px-2">
      <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-brand-600 font-bold text-white">
        O
      </div>
      <div className="leading-tight">
        <div className="font-bold text-slate-900">OMNILIFE</div>
        <div className="text-[10px] uppercase tracking-wider text-slate-400">
          AI Orchestrator
        </div>
      </div>
    </div>
  );
}

export default function Layout() {
  const { user, logout } = useAuth();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);

  const canSee = (item) => !item.roles || item.roles.includes(user?.role);

  const navLinks = (
    <nav className="space-y-1">
      {NAV.filter(canSee).map((item, i) =>
        item.section ? (
          <div
            key={`s-${i}`}
            className="px-3 pb-1 pt-4 text-[10px] font-semibold uppercase tracking-wider text-slate-400"
          >
            {item.section}
          </div>
        ) : (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.end}
            onClick={() => setOpen(false)}
            className={({ isActive }) =>
              `flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition ${
                isActive
                  ? "bg-brand-50 text-brand-700"
                  : "text-slate-600 hover:bg-slate-100"
              }`
            }
          >
            <span aria-hidden>{item.icon}</span>
            {item.label}
          </NavLink>
        )
      )}
    </nav>
  );

  return (
    <div className="flex min-h-screen bg-slate-50">
      {/* Sidebar (desktop) */}
      <aside className="hidden w-64 flex-col border-r border-slate-200 bg-white p-3 lg:flex">
        <div className="py-3">
          <Brand />
        </div>
        <div className="flex-1 overflow-y-auto">{navLinks}</div>
      </aside>

      {/* Mobile drawer */}
      {open && (
        <div className="fixed inset-0 z-40 lg:hidden">
          <div className="absolute inset-0 bg-black/30" onClick={() => setOpen(false)} />
          <aside className="absolute left-0 top-0 h-full w-64 overflow-y-auto bg-white p-3 shadow-xl">
            <div className="py-3">
              <Brand />
            </div>
            {navLinks}
          </aside>
        </div>
      )}

      {/* Main column */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex items-center justify-between border-b border-slate-200 bg-white/80 px-4 py-3 backdrop-blur">
          <div className="flex items-center gap-3">
            <button
              className="btn-ghost px-2 py-1 lg:hidden"
              onClick={() => setOpen(true)}
              aria-label="Open menu"
            >
              ☰
            </button>
            <span className="text-sm text-slate-500">
              Signed in as{" "}
              <span className="font-semibold text-slate-800">
                {user?.full_name || user?.email}
              </span>{" "}
              <span className="chip bg-slate-100 text-slate-600">{user?.role}</span>
            </span>
          </div>
          <div className="flex items-center gap-2">
            <button className="btn-ghost" onClick={() => navigate("/notifications")}>
              🔔
            </button>
            <button className="btn-ghost" onClick={logout}>
              Sign out
            </button>
          </div>
        </header>

        <main className="mx-auto w-full max-w-6xl flex-1 p-4 md:p-6">
          <Outlet />
        </main>

        <footer className="border-t border-slate-200 bg-white px-6 py-4">
          <DisclaimerBanner compact />
        </footer>
      </div>
    </div>
  );
}
