import { Activity, Database, Gauge, LayoutDashboard, ListChecks, Menu, PackageSearch, TrendingUp, X } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, NavLink, Outlet, useLocation } from "react-router-dom";
import { api } from "../api";
import { useResource } from "../hooks";
import { ThemeToggle } from "../theme";
import { REPO_URL, Wordmark } from "./Brand";

const NAV = [
  { to: "/app", label: "Overview", icon: LayoutDashboard, end: true },
  { to: "/app/sources", label: "Data sources", icon: Database },
  { to: "/app/runs", label: "Extraction runs", icon: ListChecks },
  { to: "/app/products", label: "Product explorer", icon: PackageSearch },
  { to: "/app/changes", label: "Price monitoring", icon: TrendingUp },
  { to: "/app/quality", label: "Data quality", icon: Gauge },
];

function ActiveRunHint() {
  // Only shown while the API reports a running extraction.
  const { data } = useResource(() => api.runs({ status: "running", page_size: 1 }), [], { poll: true, pollMs: 4000 });
  const run = data?.items[0];
  if (!run) return null;
  return (
    <NavLink to={`/app/runs/${run.id}`} className="mx-3 mb-3 flex items-center gap-2 rounded-md border border-accent/30 px-3 py-2 text-sm text-accent hover:bg-accent/10">
      <Activity aria-hidden className="size-4" />
      Run #{run.id} in progress
    </NavLink>
  );
}

function NavItems({ onNavigate }: { onNavigate?: () => void }) {
  return (
    <ul className="space-y-px px-3">
      {NAV.map(({ to, label, icon: Icon, end }) => (
        <li key={to}>
          <NavLink
            to={to}
            end={end}
            onClick={onNavigate}
            className={({ isActive }) =>
              `relative flex items-center gap-3 rounded-md px-3 py-2 text-[14.5px] transition-colors ${
                isActive
                  ? "bg-raised font-medium text-ink before:absolute before:inset-y-2 before:left-0 before:w-0.5 before:rounded-full before:bg-coral"
                  : "text-muted hover:bg-raised/50 hover:text-ink"
              }`
            }
          >
            <Icon aria-hidden className="size-[17px] shrink-0" />
            {label}
          </NavLink>
        </li>
      ))}
    </ul>
  );
}

function SidebarFooter() {
  return (
    <ul className="space-y-1.5 px-6 pb-6 text-sm text-faint">
      <li>
        <Link to="/" className="hover:text-ink">
          Product site
        </Link>
      </li>
      <li>
        <a href="/docs" target="_blank" rel="noreferrer" className="hover:text-ink">
          API reference
        </a>
      </li>
      <li>
        <a href={REPO_URL} target="_blank" rel="noreferrer" className="hover:text-ink">
          Source code
        </a>
      </li>
    </ul>
  );
}

export function Layout() {
  const [open, setOpen] = useState(false);
  const location = useLocation();
  useEffect(() => setOpen(false), [location.pathname]);

  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[236px_1fr]">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-3 focus:top-3 focus:z-50 focus:rounded focus:bg-accent focus:px-3 focus:py-2 focus:text-night">
        Skip to content
      </a>
      <aside className="sticky top-0 hidden h-screen flex-col border-r border-rule bg-sidebar lg:flex">
        <Link to="/app" className="px-6 pb-7 pt-6" aria-label="CatalogPulse dashboard home">
          <Wordmark />
        </Link>
        <nav aria-label="Dashboard">
          <NavItems />
        </nav>
        <div className="mt-auto">
          <ActiveRunHint />
          <div className="flex items-end justify-between pr-4">
            <SidebarFooter />
            <ThemeToggle className="mb-6" />
          </div>
        </div>
      </aside>

      <div className="sticky top-0 z-30 flex items-center justify-between border-b border-rule bg-sidebar/95 px-4 py-3 backdrop-blur lg:hidden">
        <Link to="/app" aria-label="CatalogPulse dashboard home">
          <Wordmark />
        </Link>
        <div className="flex items-center gap-2">
          <ThemeToggle />
          <button className="btn-quiet h-9 px-2.5" onClick={() => setOpen((o) => !o)} aria-expanded={open} aria-controls="mobile-nav" aria-label={open ? "Close menu" : "Open menu"}>
            {open ? <X aria-hidden className="size-5" /> : <Menu aria-hidden className="size-5" />}
          </button>
        </div>
      </div>
      {open && (
        <nav id="mobile-nav" aria-label="Dashboard" className="fixed inset-x-0 top-[61px] z-20 border-b border-rule bg-sidebar pt-3 shadow-2xl lg:hidden">
          <NavItems onNavigate={() => setOpen(false)} />
          <div className="mt-4">
            <ActiveRunHint />
            <SidebarFooter />
          </div>
        </nav>
      )}

      <main id="main" className="min-w-0 px-4 py-7 sm:px-8 lg:px-12 lg:py-10">
        <div className="mx-auto max-w-[1200px]">
          <Outlet />
        </div>
      </main>
    </div>
  );
}
