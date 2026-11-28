import { ArrowDownRight, ArrowUpRight, Play } from "lucide-react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { RunTimeline } from "../components/charts";
import { Empty, ErrorState, Figure, FigureRow, Loading, PageHeader, Panel, StatusBadge } from "../components/ui";
import { availabilityLabel, dateTime, duration, int, money, relative, signedMoney } from "../format";
import { useResource } from "../hooks";

export function OverviewPage() {
  const ov = useResource(api.overview, [], { poll: true, pollMs: 5000 });
  const active = ov.data?.active_runs[0];
  const live = useResource(() => (active ? api.run(active.id) : Promise.resolve(null)), [active?.id], {
    poll: Boolean(active),
    pollMs: 2000,
  });

  if (!ov.data) {
    return (
      <>
        <PageHeader title="Overview" />
        <Panel>{ov.error ? <ErrorState error={ov.error} onRetry={ov.reload} /> : <Loading />}</Panel>
      </>
    );
  }
  const d = ov.data;
  const last = d.last_run;

  if (d.runs_total === 0) {
    return (
      <>
        <PageHeader title="Overview" />
        <Panel>
          <Empty title="No extraction has run yet">
            <p>Start a run from Data sources. Products, run metrics and price history will show here once data has been collected.</p>
            <Link to="/app/sources" className="btn-primary mt-4">
              <Play aria-hidden className="size-4" /> Go to data sources
            </Link>
          </Empty>
        </Panel>
      </>
    );
  }

  return (
    <>
      <PageHeader
        title="Overview"
        intro={
          last ? (
            <>
              Last extraction finished {relative(last.finished_at ?? last.started_at)} with{" "}
              <span className="text-ink">{int(last.records_valid)} valid records</span>.{" "}
              {d.active_runs.length > 0 ? "An extraction is running now." : ""}
            </>
          ) : undefined
        }
        actions={
          <Link to="/app/sources" className="btn-primary">
            <Play aria-hidden className="size-4" /> Start extraction
          </Link>
        }
      />

      <FigureRow className="mb-10 border-t-0 pt-0">
        <Figure label="Products tracked" value={int(d.products_total)} note={`${int(d.categories_total)} categories`} />
        <Figure label="In stock" value={int(d.products_in_stock)} note={`${int(d.products_total - d.products_in_stock)} not in stock`} />
        <Figure label="Average price" value={d.avg_price ? money(d.avg_price, d.currency) : "—"} note={d.currency ? `Across all products, ${d.currency}` : "Mixed currencies"} />
        <Figure label="Price changes" value={int(d.price_changes_total)} note="Detected across all runs" tone={d.price_changes_total ? "warn" : undefined} />
        <Figure label="Stock changes" value={int(d.availability_changes_total)} note="Availability flips" tone={d.availability_changes_total ? "warn" : undefined} />
        <Figure label="Observations" value={int(d.snapshots_total)} note={`From ${int(d.runs_total)} runs`} />
      </FigureRow>

      <Panel
        className="mb-10"
        title="Run timeline"
        aside={
          <span>
            {d.runs_by_status.map((s) => `${s.count} ${s.key}`).join(", ")}
          </span>
        }
      >
        {active && live.data && (
          <Link to={`/app/runs/${active.id}`} className="mb-5 flex flex-wrap items-center gap-x-4 gap-y-2 rounded-md border border-accent/30 bg-accent/[0.07] px-4 py-3 text-sm">
            <StatusBadge status="running" />
            <span>
              Run #{active.id}: {int(live.data.pages_fetched)} of {int(live.data.pages_discovered)} pages fetched,{" "}
              {int(live.data.records_valid)} valid records so far
            </span>
            <span className="ml-auto text-muted">{duration(live.data.elapsed_ms)} elapsed</span>
          </Link>
        )}
        {d.trend.length ? (
          <RunTimeline points={d.trend} activeProgress={active ? (live.data?.progress ?? 0) : null} />
        ) : (
          <p className="text-sm text-muted">The first run is still in progress.</p>
        )}
      </Panel>

      <div className="grid gap-10 xl:grid-cols-[1.55fr_1fr] xl:gap-8">
        <Panel title="Recent runs" aside={<Link className="text-accent hover:underline" to="/app/runs">All runs</Link>} flush>
          <div className="overflow-x-auto">
            <table className="table-cp">
              <thead>
                <tr>
                  <th>Run</th>
                  <th>Status</th>
                  <th>Started</th>
                  <th className="text-right">Valid</th>
                  <th className="text-right">New</th>
                  <th className="text-right">Changed</th>
                  <th className="text-right">Duration</th>
                </tr>
              </thead>
              <tbody>
                {d.recent_runs.map((r) => (
                  <tr key={r.id}>
                    <td className="whitespace-nowrap">
                      <Link className="font-medium text-accent hover:underline" to={`/app/runs/${r.id}`}>
                        #{r.id}
                      </Link>
                      {r.sample && <span className="ml-2 text-xs text-faint">sample</span>}
                    </td>
                    <td><StatusBadge status={r.status} /></td>
                    <td className="whitespace-nowrap text-muted">{dateTime(r.started_at)}</td>
                    <td className="text-right tabular-nums">{int(r.records_valid)}</td>
                    <td className="text-right tabular-nums">{int(r.records_inserted)}</td>
                    <td className="text-right tabular-nums">{int(r.records_updated)}</td>
                    <td className="whitespace-nowrap text-right tabular-nums text-muted">{duration(r.duration_ms)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>

        <Panel title="Latest changes" aside={<Link className="text-accent hover:underline" to="/app/changes">Price monitoring</Link>} flush>
          {d.recent_changes.length === 0 ? (
            <Empty title="No changes detected yet">Changes appear when a later run sees a different price or stock status than the run before it.</Empty>
          ) : (
            <ul className="divide-y divide-rule/70">
              {d.recent_changes.map((c) => {
                const priceChanged = c.changed_fields.includes("price");
                const up = priceChanged && Number(c.price_delta) > 0;
                return (
                  <li key={c.snapshot_id} className="flex items-start gap-3 px-5 py-3">
                    {priceChanged ? (
                      up ? <ArrowUpRight aria-hidden className="mt-0.5 size-4 text-bad" /> : <ArrowDownRight aria-hidden className="mt-0.5 size-4 text-ok" />
                    ) : (
                      <span aria-hidden className="mt-1.5 size-2 rounded-full bg-warn" />
                    )}
                    <div className="min-w-0 flex-1">
                      <Link to={`/app/products/${c.product_id}`} className="block truncate font-medium hover:text-accent">
                        {c.title}
                      </Link>
                      <p className="text-sm text-muted">
                        {priceChanged && (
                          <>
                            {money(c.previous_price, c.currency)} to {money(c.price, c.currency)} ({signedMoney(c.price_delta, c.currency)})
                          </>
                        )}
                        {priceChanged && c.changed_fields.includes("availability") && "; "}
                        {c.changed_fields.includes("availability") && (
                          <>
                            {availabilityLabel[c.previous_availability ?? "unknown"]} to {availabilityLabel[c.availability]}
                          </>
                        )}
                      </p>
                    </div>
                    <span className="shrink-0 text-xs text-faint">Run #{c.run_id}</span>
                  </li>
                );
              })}
            </ul>
          )}
        </Panel>
      </div>
    </>
  );
}
