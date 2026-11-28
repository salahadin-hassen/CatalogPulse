import { AlertTriangle, ChevronLeft, ChevronRight, Inbox, Loader2, RefreshCw } from "lucide-react";
import type { ReactNode } from "react";
import type { RunStatus } from "../api";

export function PageHeader({ title, intro, actions }: { title: string; intro?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="mb-7 flex flex-wrap items-end justify-between gap-4">
      <div className="max-w-2xl">
        <h1 className="text-display font-semibold">{title}</h1>
        {intro && <p className="mt-2 text-[15px] leading-relaxed text-muted">{intro}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}

export function Panel({
  title,
  aside,
  children,
  className = "",
  flush = false,
}: {
  title?: ReactNode;
  aside?: ReactNode;
  children: ReactNode;
  className?: string;
  flush?: boolean;
}) {
  return (
    <section className={`rounded-lg border border-rule bg-panel ${className}`}>
      {title && (
        <div className="flex items-center justify-between gap-3 border-b border-rule px-5 py-3.5">
          <h2 className="text-[15px] font-semibold">{title}</h2>
          {aside && <div className="text-sm text-muted">{aside}</div>}
        </div>
      )}
      <div className={flush ? "" : "p-5"}>{children}</div>
    </section>
  );
}

const STATUS: Record<RunStatus, { label: string; cls: string }> = {
  running: { label: "Running", cls: "text-cyan border-cyan/40 bg-cyan/10" },
  succeeded: { label: "Succeeded", cls: "text-ok border-ok/35 bg-ok/10" },
  partial: { label: "Partial", cls: "text-warn border-warn/40 bg-warn/10" },
  failed: { label: "Failed", cls: "text-bad border-bad/40 bg-bad/10" },
};

export function StatusBadge({ status }: { status: RunStatus }) {
  const s = STATUS[status];
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 text-xs font-medium ${s.cls}`}>
      {status === "running" ? (
        <Loader2 aria-hidden className="size-3 animate-spin" />
      ) : (
        <span aria-hidden className="size-1.5 rounded-full bg-current" />
      )}
      {s.label}
    </span>
  );
}

export function Loading({ label = "Loading" }: { label?: string }) {
  return (
    <div role="status" className="flex items-center gap-2 px-5 py-10 text-sm text-muted">
      <Loader2 aria-hidden className="size-4 animate-spin text-cyan" /> {label}…
    </div>
  );
}

export function ErrorState({ error, onRetry }: { error: Error; onRetry?: () => void }) {
  return (
    <div role="alert" className="flex flex-wrap items-start gap-3 px-5 py-6 text-sm">
      <AlertTriangle aria-hidden className="mt-0.5 size-4 shrink-0 text-bad" />
      <div className="min-w-0 flex-1">
        <p className="font-medium text-ink">Couldn't load this data</p>
        <p className="mt-0.5 text-muted">{error.message}</p>
      </div>
      {onRetry && (
        <button className="btn-quiet" onClick={onRetry}>
          <RefreshCw aria-hidden className="size-4" /> Retry
        </button>
      )}
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center px-5 py-12 text-center">
      <Inbox aria-hidden className="size-6 text-faint" />
      <p className="mt-3 font-medium">{title}</p>
      {children && <div className="mt-1 max-w-md text-sm text-muted">{children}</div>}
    </div>
  );
}

export function Pager({
  page,
  pages,
  total,
  pageSize,
  onPage,
  noun = "results",
}: {
  page: number;
  pages: number;
  total: number;
  pageSize: number;
  onPage: (p: number) => void;
  noun?: string;
}) {
  if (total === 0) return null;
  const from = (page - 1) * pageSize + 1;
  const to = Math.min(page * pageSize, total);
  return (
    <nav aria-label="Pagination" className="flex items-center justify-between gap-3 px-5 py-3 text-sm text-muted">
      <span>
        {from.toLocaleString("en-GB")}–{to.toLocaleString("en-GB")} of {total.toLocaleString("en-GB")} {noun}
      </span>
      <div className="flex items-center gap-1">
        <button className="btn-quiet h-8 px-2" disabled={page <= 1} onClick={() => onPage(page - 1)} aria-label="Previous page">
          <ChevronLeft aria-hidden className="size-4" />
        </button>
        <span className="px-2 tabular-nums">
          Page {page} of {Math.max(pages, 1)}
        </span>
        <button className="btn-quiet h-8 px-2" disabled={page >= pages} onClick={() => onPage(page + 1)} aria-label="Next page">
          <ChevronRight aria-hidden className="size-4" />
        </button>
      </div>
    </nav>
  );
}

/** A labelled figure. `tone` colours only the value, and only when it signals something. */
export function Figure({
  label,
  value,
  note,
  tone,
}: {
  label: string;
  value: ReactNode;
  note?: ReactNode;
  tone?: "ok" | "warn" | "bad" | "cyan";
}) {
  const toneCls = tone ? { ok: "text-ok", warn: "text-warn", bad: "text-bad", cyan: "text-cyan" }[tone] : "";
  return (
    <div className="min-w-0">
      <dt className="text-sm text-muted">{label}</dt>
      <dd className={`mt-1 text-2xl font-semibold tabular-nums ${toneCls}`}>{value}</dd>
      {note && <dd className="mt-0.5 text-xs text-faint">{note}</dd>}
    </div>
  );
}

export function Meter({ rate, tone = "cyan", label }: { rate: number | null; tone?: "cyan" | "ok" | "warn" | "bad"; label: string }) {
  const color = { cyan: "bg-cyan", ok: "bg-ok", warn: "bg-warn", bad: "bg-bad" }[tone];
  const pctVal = rate === null ? 0 : Math.max(0, Math.min(1, rate)) * 100;
  return (
    <div
      role="meter"
      aria-label={label}
      aria-valuemin={0}
      aria-valuemax={100}
      aria-valuenow={rate === null ? undefined : Math.round(pctVal)}
      className="h-1.5 w-full overflow-hidden rounded-full bg-rule"
    >
      <div className={`h-full rounded-full ${color} transition-[width] duration-500`} style={{ width: `${pctVal}%` }} />
    </div>
  );
}

export function rateTone(rate: number | null): "ok" | "warn" | "bad" | undefined {
  if (rate === null) return undefined;
  if (rate >= 0.999) return "ok";
  if (rate >= 0.95) return "warn";
  return "bad";
}
