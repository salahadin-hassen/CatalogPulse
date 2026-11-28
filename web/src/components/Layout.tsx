import {
  Activity,
  Database,
  Gauge,
  LayoutDashboard,
  ListChecks,
  Menu,
  PackageSearch,
  TrendingUp,
  X,
} from "lucide-react";
import { useEffect, useState } from "react";
import { NavLink, Outlet, useLocation } from "react-router-dom";
import { api } from "../api";
import { useResource } from "../hooks";

const NAV = [
  { to: "/", label: "Overview", icon: LayoutDashboard, end: true },
  { to: "/sources", label: "Data sources", icon: Database },
  { to: "/runs", label: "Extraction runs", icon: ListChecks },
  { to: "/products", label: "Product explorer", icon: PackageSearch },
  { to: "/changes", label: "Price monitoring", icon: TrendingUp },
  { to: "/quality", label: "Data quality", icon: Gauge },
];

function Brand() {
  return (
    <div className="flex items-center gap-2.5 px-2">
      <svg viewBox="0 0 32 32" className="size-7" aria-hidden>
        <rect width="32" height="32" rx="7" fill="#1a2840" />
        <path d="M5 17h6l3-8 4 15 3-7h6" fill="none" stroke="#38C6DE" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
      </svg>
      <span className="text-[17px] font-semibold tracking-tight">CatalogPulse</span>
    </div>
  );
}

function ActiveRunHint() {
  // A quiet, real indicator: only shown while the API reports a running extraction.
  const { data } = useResource(() => api.runs({ status: "running", page_size: 1 }), [], { poll: true, pollMs: 4000 });
  const run = data?.items[0];
  if (!run) return null;
  return (
    <NavLink to={`/runs/${run.id}`} className="mx-3 mb-3 flex items-center gap-2 rounded-md border border-cyan/30 bg-cyan/10 px-3 py-2 text-sm text-cyan">
      <Activity aria-hidden className="size-4 animate-pulse" />
      Run #{run.id} in progress
    </NavLink>
  );
}

function NavItems({ onNavigate }: { onNavigate?: () => void }) {
  return (
    <ul className="space-y-0.5 px-3">
      {NAV.map(({ to, label, icon: Icon, end }) => (
        <li key={to}>
          <NavLink
            to={to}
            end={end}
            onClick={onNavigate}
            className={({ isActive }) =>
              `flex items-center gap-3 rounded-md px-3 py-2 text-[14.5px] transition-colors ${
                isActive ? "bg-raised font-medium text-ink shadow-[inset_2px_0_0_var(--color-cyan)]" : "text-muted hover:bg-raised/60 hover:text-ink"
              }`
            }
          >
            <Icon aria-hidden className="size-[18px] shrink-0" />
            {label}
          </NavLink>
        </li>
      ))}
    </ul>
  );
}

export function Layout() {
  const [open, setOpen] = useState(false);
  const location = useLocation();
  useEffect(() => setOpen(false), [location.pathname]);

  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[248px_1fr]">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-3 focus:top-3 focus:z-50 focus:rounded focus:bg-cyan focus:px-3 focus:py-2 focus:text-night">
        Skip to content
      </a>
      <aside className="sticky top-0 hidden h-screen flex-col border-r border-rule bg-[#0b1322] lg:flex">
        <div className="py-5">
          <Brand />
        </div>
        <nav aria-label="Main">
          <NavItems />
        </nav>
        <div className="mt-auto">
          <ActiveRunHint />
          <p className="px-5 pb-5 text-xs leading-relaxed text-faint">
            Allowlisted sources only.{" "}
            <a className="underline decoration-faint/50 underline-offset-2 hover:text-muted" href="/docs" target="_blank" rel="noreferrer">
              API docs
            </a>
          </p>
        </div>
      </aside>

      <div className="sticky top-0 z-30 flex items-center justify-between border-b border-rule bg-[#0b1322]/95 px-4 py-3 backdrop-blur lg:hidden">
        <Brand />
        <button className="btn-quiet h-9 px-2.5" onClick={() => setOpen((o) => !o)} aria-expanded={open} aria-controls="mobile-nav" aria-label={open ? "Close menu" : "Open menu"}>
          {open ? <X aria-hidden className="size-5" /> : <Menu aria-hidden className="size-5" />}
        </button>
      </div>
      {open && (
        <nav id="mobile-nav" aria-label="Main" className="fixed inset-x-0 top-[61px] z-20 border-b border-rule bg-[#0b1322] py-3 shadow-2xl lg:hidden">
          <NavItems onNavigate={() => setOpen(false)} />
          <div className="mt-3">
            <ActiveRunHint />
          </div>
        </nav>
      )}

      <main id="main" className="min-w-0 px-4 py-7 sm:px-8 lg:px-10 lg:py-9">
        <div className="mx-auto max-w-[1240px]">
          <Outlet />
        </div>
      </main>
    </div>
  );
}
