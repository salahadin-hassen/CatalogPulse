import { ExternalLink } from "lucide-react";
import { type ReactNode, useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { api, type RunStatus } from "../api";
import { Empty, ErrorState, Figure, Loading, Meter, PageHeader, Pager, Panel, StatusBadge, rateTone } from "../components/ui";
import { dateTime, duration, eventLabel, int, pct } from "../format";
import { useResource } from "../hooks";

const STATUSES: (RunStatus | "")[] = ["", "running", "succeeded", "partial", "failed"];

export function RunsPage() {
  const [sp, setSp] = useSearchParams();
  const page = Number(sp.get("page") ?? 1) || 1;
  const status = (sp.get("status") ?? "") as RunStatus | "";
  const runs = useResource(() => api.runs({ page, page_size: 20, status: status || undefined }), [page, status], {
    poll: true,
    pollMs: 5000,
  });
  const set = (k: string, v: string) => {
    const next = new URLSearchParams(sp);
    if (v) next.set(k, v);
    else next.delete(k);
    if (k !== "page") next.delete("page");
    setSp(next);
  };

  return (
    <>
      <PageHeader title="Extraction runs" intro="Every run with the counters it recorded while it executed." />
      <Panel
        flush
        title={
          <label className="flex items-center gap-2 text-sm font-normal">
            <span className="text-muted">Status</span>
            <select className="field h-8" value={status} onChange={(e) => set("status", e.target.value)}>
              {STATUSES.map((s) => (
                <option key={s} value={s}>
                  {s ? s[0]!.toUpperCase() + s.slice(1) : "All"}
                </option>
              ))}
            </select>
          </label>
        }
        aside={runs.data ? `${int(runs.data.total)} runs` : undefined}
      >
        {!runs.data ? (
          runs.error ? <ErrorState error={runs.error} onRetry={runs.reload} /> : <Loading />
        ) : runs.data.items.length === 0 ? (
          <Empty title={status ? `No ${status} runs` : "No runs yet"}>
            {status ? "Try another status filter." : <Link className="text-accent hover:underline" to="/app/sources">Start one from Data sources.</Link>}
          </Empty>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="table-cp">
                <thead>
                  <tr>
                    <th>Run</th>
                    <th>Status</th>
                    <th>Started</th>
                    <th className="text-right">Pages</th>
                    <th className="text-right">Valid</th>
                    <th className="text-right">Invalid</th>
                    <th className="text-right">New</th>
                    <th className="text-right">Changed</th>
                    <th className="text-right">Failed requests</th>
                    <th className="text-right">Price changes</th>
                    <th className="text-right">Duration</th>
                  </tr>
                </thead>
                <tbody>
                  {runs.data.items.map((r) => (
                    <tr key={r.id}>
                      <td className="whitespace-nowrap">
                        <Link className="font-medium text-accent hover:underline" to={`/app/runs/${r.id}`}>
                          #{r.id}
                        </Link>
                        {r.sample && <span className="ml-2 text-xs text-faint">sample</span>}
                      </td>
                      <td><StatusBadge status={r.status} /></td>
                      <td className="whitespace-nowrap text-muted">{dateTime(r.started_at)}</td>
                      <td className="text-right tabular-nums">
                        {int(r.pages_fetched)}
                        <span className="text-faint">/{int(r.pages_discovered)}</span>
                      </td>
                      <td className="text-right tabular-nums">{int(r.records_valid)}</td>
                      <td className={`text-right tabular-nums ${r.records_invalid ? "text-bad" : "text-muted"}`}>{int(r.records_invalid)}</td>
                      <td className="text-right tabular-nums">{int(r.records_inserted)}</td>
                      <td className="text-right tabular-nums">{int(r.records_updated)}</td>
                      <td className={`text-right tabular-nums ${r.requests_failed ? "text-bad" : "text-muted"}`}>{int(r.requests_failed)}</td>
                      <td className={`text-right tabular-nums ${r.price_changes ? "text-warn" : "text-muted"}`}>{int(r.price_changes)}</td>
                      <td className="whitespace-nowrap text-right tabular-nums text-muted">{duration(r.duration_ms)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pager page={runs.data.page} pages={runs.data.pages} total={runs.data.total} pageSize={runs.data.page_size} onPage={(p) => set("page", String(p))} noun="runs" />
          </>
        )}
      </Panel>
    </>
  );
}

export function RunDetailPage() {
  const id = Number(useParams().id);
  const [sp, setSp] = useSearchParams();
  const level = sp.get("level") ?? "problems";
  const evPage = Number(sp.get("page") ?? 1) || 1;

  const [running, setRunning] = useState(false);
  const run = useResource(() => api.run(id), [id], { poll: running, pollMs: 1500 });
  const r = run.data?.id === id ? run.data : undefined;
  useEffect(() => setRunning(r?.status === "running"), [r?.status]);
  const events = useResource(() => api.runEvents(id, { level: level === "all" ? undefined : level, page: evPage, page_size: 25 }), [id, level, evPage, r?.status], {
    poll: running,
    pollMs: 3000,
  });

  if (!r) {
    return (
      <>
        <PageHeader title={`Run #${id}`} />
        <Panel>{run.error ? <ErrorState error={run.error} onRetry={run.reload} /> : <Loading />}</Panel>
      </>
    );
  }
  const persisted = r.records_inserted + r.records_updated + r.records_unchanged;
  const setLevel = (v: string) => setSp(v === "problems" ? {} : { level: v });

  return (
    <>
      <PageHeader
        title={`Run #${r.id}`}
        intro={
          <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <StatusBadge status={r.status} />
            <span>
              {r.source_name}, started {dateTime(r.started_at)}
              {r.finished_at ? `, finished in ${duration(r.duration_ms)}` : `, ${duration(r.elapsed_ms)} elapsed`}
              {r.sample ? `. Sample limited to ${String(r.config_snapshot.max_listing_pages)} listing page(s).` : "."}
            </span>
          </span>
        }
        actions={
          <Link to={`/app/changes?run_id=${r.id}`} className="btn-quiet">
            Changes in this run
          </Link>
        }
      />

      {running && (
        <section aria-label="Progress" className="mb-8 border-l-2 border-accent pl-5">
          <div className="flex flex-wrap items-baseline justify-between gap-2 text-sm">
            <span className="font-medium text-accent">Extraction in progress</span>
            <span className="tabular-nums text-muted">
              {int(r.pages_fetched)} of {int(r.pages_discovered)} pages discovered so far ({pct(r.progress)})
            </span>
          </div>
          <div className="mt-3">
            <Meter rate={r.progress} label="Pages fetched" />
          </div>
          <p className="mt-3 text-xs text-faint">
            Counters update every couple of seconds. Pages discovered grows while listing pages are being followed, then holds steady.
          </p>
        </section>
      )}

      {r.error_summary && !running && (
        <div role="status" className={`mb-8 border-l-2 pl-5 text-sm ${r.status === "failed" ? "border-bad" : "border-warn"}`}>
          <p className={`font-medium ${r.status === "failed" ? "text-bad" : "text-warn"}`}>{r.status === "failed" ? "Why this run failed" : "Why this run is partial"}</p>
          <p className="mt-1 text-muted">{r.error_summary}</p>
        </div>
      )}

      <div className="surface mb-10 grid lg:grid-cols-3 lg:divide-x lg:divide-rule max-lg:divide-y max-lg:divide-rule">
        <MetricGroup title="Crawl">
          <Figure label="Pages fetched" value={`${int(r.pages_fetched)}/${int(r.pages_discovered)}`} tone={rateTone(r.extraction_success_rate)} note={`${pct(r.extraction_success_rate)} success`} />
          <Figure label="HTTP requests" value={int(r.requests_made)} note={r.avg_request_ms ? `avg ${r.avg_request_ms} ms` : undefined} />
          <Figure label="Failed requests" value={int(r.requests_failed)} tone={r.requests_failed ? "bad" : undefined} />
          <Figure label="Retries" value={int(r.retries)} tone={r.retries ? "warn" : undefined} />
        </MetricGroup>
        <MetricGroup title="Records">
          <Figure label="Extracted" value={int(r.records_extracted)} note={r.expected_records ? `Source lists ${int(r.expected_records)}` : undefined} />
          <Figure label="Valid" value={int(r.records_valid)} tone={rateTone(r.validation_success_rate)} note={`${pct(r.validation_success_rate)} validation`} />
          <Figure label="Rejected" value={int(r.records_invalid + r.parse_failures)} tone={r.records_invalid + r.parse_failures ? "bad" : undefined} note={`${int(r.parse_failures)} parse, ${int(r.records_invalid)} validation`} />
          <Figure label="Duplicates skipped" value={int(r.records_duplicate)} />
        </MetricGroup>
        <MetricGroup title="Stored">
          <Figure label="New products" value={int(r.records_inserted)} />
          <Figure label="Updated" value={int(r.records_updated)} note={`${int(r.records_unchanged)} unchanged`} />
          <Figure label="Price / stock changes" value={`${int(r.price_changes)} / ${int(r.availability_changes)}`} tone={r.price_changes + r.availability_changes ? "warn" : undefined} />
          <Figure
            label="Completeness"
            value={pct(r.completeness_rate)}
            tone={rateTone(r.completeness_rate)}
            note={r.completeness_rate === null ? (r.sample ? "Not checked for samples" : "Not available yet") : `${int(persisted)} stored, ${int(r.snapshots_created)} snapshots`}
          />
        </MetricGroup>
      </div>

      <Panel
        flush
        title="Event log"
        aside={
          <label className="flex items-center gap-2">
            <span>Show</span>
            <select className="field h-8" value={level} onChange={(e) => setLevel(e.target.value)}>
              <option value="problems">Warnings and errors</option>
              <option value="error">Errors only</option>
              <option value="all">Everything</option>
            </select>
          </label>
        }
      >
        {!events.data ? (
          events.error ? <ErrorState error={events.error} onRetry={events.reload} /> : <Loading />
        ) : events.data.items.length === 0 ? (
          <Empty title={level === "all" ? "No events recorded" : "No warnings or errors"}>
            {level === "all" ? undefined : "Every page in this run was fetched, parsed and validated without problems."}
          </Empty>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="table-cp">
                <thead>
                  <tr>
                    <th>Time</th>
                    <th>Event</th>
                    <th>Details</th>
                  </tr>
                </thead>
                <tbody>
                  {events.data.items.map((e) => (
                    <tr key={e.id}>
                      <td className="whitespace-nowrap text-muted">{new Date(e.occurred_at).toLocaleTimeString("en-GB")}</td>
                      <td className="whitespace-nowrap">
                        <span className={e.level === "error" ? "text-bad" : e.level === "warning" ? "text-warn" : "text-ink"}>{eventLabel(e.event_type)}</span>
                      </td>
                      <td className="min-w-[320px]">
                        <p>{e.message}</p>
                        {e.url && (
                          <a href={e.url} target="_blank" rel="noreferrer" className="mt-0.5 inline-flex max-w-full items-center gap-1 truncate text-xs text-muted hover:text-accent">
                            <span className="truncate">{e.url}</span> <ExternalLink aria-hidden className="size-3 shrink-0" />
                          </a>
                        )}
                        {e.level !== "info" && Object.keys(e.context).length > 0 && (
                          <details className="mt-1 text-xs text-muted">
                            <summary className="cursor-pointer hover:text-ink">Context</summary>
                            <pre className="mt-1 max-h-64 overflow-auto rounded bg-night p-2 text-[11px] leading-relaxed whitespace-pre-wrap">{JSON.stringify(e.context, null, 2)}</pre>
                          </details>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pager
              page={events.data.page}
              pages={events.data.pages}
              total={events.data.total}
              pageSize={events.data.page_size}
              onPage={(p) => setSp({ ...(level !== "problems" ? { level } : {}), page: String(p) })}
              noun="events"
            />
          </>
        )}
      </Panel>
    </>
  );
}

function MetricGroup({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="p-5">
      <h2 className="mb-4 text-sm font-semibold">{title}</h2>
      <dl className="grid grid-cols-2 gap-x-5 gap-y-5">{children}</dl>
    </section>
  );
}
