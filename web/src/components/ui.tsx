import { AlertTriangle, ChevronLeft, ChevronRight, Loader2, RefreshCw } from "lucide-react";
import type { ReactNode } from "react";
import type { RunStatus } from "../api";

export function PageHeader({ title, intro, actions }: { title: string; intro?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="mb-8 flex flex-wrap items-end justify-between gap-x-6 gap-y-4 border-b border-rule pb-6">
      <div className="min-w-0 max-w-2xl">
        <h1 className="text-[2.125rem] leading-tight font-semibold tracking-[-0.03em]">{title}</h1>
        {intro && <div className="mt-2 text-[15px] leading-relaxed text-muted">{intro}</div>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}

/**
 * A titled block. The heading sits above the content, not in a header bar, so
 * a page reads as sections rather than a stack of cards. `flush` content
 * (tables, lists) goes edge to edge inside the surface.
 */
export function Panel({
  title,
  aside,
  children,
  className = "",
  flush = false,
  bare = false,
}: {
  title?: ReactNode;
  aside?: ReactNode;
  children: ReactNode;
  className?: string;
  flush?: boolean;
  bare?: boolean;
}) {
  return (
    <section className={className}>
      {(title || aside) && (
        <div className="mb-3 flex min-h-8 flex-wrap items-center justify-between gap-x-4 gap-y-2">
          {title && <h2 className="text-base font-semibold">{title}</h2>}
          {aside && <div className="text-sm text-muted">{aside}</div>}
        </div>
      )}
      {bare ? children : <div className={`surface ${flush ? "overflow-hidden" : "p-5"}`}>{children}</div>}
    </section>
  );
}

const STATUS: Record<RunStatus, { label: string; cls: string }> = {
  running: { label: "Running", cls: "text-accent" },
  succeeded: { label: "Succeeded", cls: "text-ink [&>span]:text-ok" },
  partial: { label: "Partial", cls: "text-warn" },
  failed: { label: "Failed", cls: "text-bad" },
};

/** Status as coloured text with a shape cue (dot or spinner), not a pill. */
export function StatusBadge({ status }: { status: RunStatus }) {
  const s = STATUS[status];
  return (
    <span className={`inline-flex items-center gap-1.5 text-sm font-medium whitespace-nowrap ${s.cls}`}>
      {status === "running" ? (
        <Loader2 aria-hidden className="size-3.5 animate-spin" />
      ) : (
        <span aria-hidden className={`size-2 ${status === "failed" ? "rotate-45 rounded-[1px]" : "rounded-full"} bg-current`} />
      )}
      {s.label}
    </span>
  );
}

export function Loading({ label = "Loading" }: { label?: string }) {
  return (
    <div role="status" className="flex items-center gap-2 px-5 py-10 text-sm text-muted">
      <Loader2 aria-hidden className="size-4 animate-spin text-accent" /> {label}…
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
    <div className="px-5 py-12 text-center">
      <p className="font-medium">{title}</p>
      {children && <div className="mx-auto mt-1.5 max-w-md text-sm leading-relaxed text-muted">{children}</div>}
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
    <nav aria-label="Pagination" className="flex items-center justify-between gap-3 border-t border-rule px-4 py-2.5 text-sm text-muted">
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
  size = "md",
}: {
  label: string;
  value: ReactNode;
  note?: ReactNode;
  tone?: "ok" | "warn" | "bad" | "accent";
  size?: "md" | "lg";
}) {
  const toneCls = tone ? { ok: "text-ok", warn: "text-warn", bad: "text-bad", accent: "text-ink" }[tone] : "";
  return (
    <div className="min-w-0">
      <dt className="text-sm text-muted">{label}</dt>
      <dd className={`mt-1 font-semibold tabular-nums ${size === "lg" ? "text-[1.75rem] leading-tight" : "text-xl"} ${toneCls}`}>{value}</dd>
      {note && <dd className="mt-0.5 text-xs text-faint">{note}</dd>}
    </div>
  );
}

/** A row of figures separated by rules, without a box around each one. */
export function FigureRow({ children, className = "" }: { children: ReactNode; className?: string }) {
  return (
    <dl
      className={`grid grid-cols-2 gap-y-6 border-y border-rule py-5 sm:grid-cols-3 xl:flex xl:divide-x xl:divide-rule [&>div]:xl:flex-1 [&>div]:xl:px-6 [&>div:first-child]:xl:pl-0 ${className}`}
    >
      {children}
    </dl>
  );
}

export function Meter({ rate, tone = "accent", label }: { rate: number | null; tone?: "accent" | "quiet" | "pass" | "ok" | "warn" | "bad"; label: string }) {
  const color = { accent: "bg-accent", quiet: "bg-faint", pass: "bg-series-same", ok: "bg-ok", warn: "bg-series-changed", bad: "bg-bad" }[tone];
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
  if (rate >= 0.999) return undefined; // complete is the expected case: no colour
  if (rate >= 0.95) return "warn";
  return "bad";
}
