import { Link } from "react-router-dom";
import { api } from "../api";
import { RateColumns } from "../components/charts";
import { Empty, ErrorState, Figure, FigureRow, Loading, Meter, PageHeader, Panel, rateTone } from "../components/ui";
import { dateTime, eventLabel, fieldLabel, int, pct } from "../format";
import { useResource } from "../hooks";

export function QualityPage() {
  const q = useResource(api.quality, []);
  if (!q.data) {
    return (
      <>
        <PageHeader title="Data quality" />
        <Panel>{q.error ? <ErrorState error={q.error} onRetry={q.reload} /> : <Loading />}</Panel>
      </>
    );
  }
  const d = q.data;
  const latest = d.latest_full_run;
  const totalRejections = d.rejections_by_type.reduce((n, r) => n + r.count, 0);

  return (
    <>
      <PageHeader
        title="Data quality"
        intro="Computed from the stored products and each run's own counters. Required fields are enforced at validation, so gaps can only appear in optional ones."
      />

      {d.products_total === 0 && d.runs.length === 0 ? (
        <Panel>
          <Empty title="No data to assess yet">
            <Link className="text-accent hover:underline" to="/app/sources">Run an extraction</Link> and quality metrics will be calculated from it.
          </Empty>
        </Panel>
      ) : (
        <>
          <Panel className="mb-10" bare title="Latest full run" aside={latest ? <Link className="text-accent hover:underline" to={`/app/runs/${latest.run_id}`}>Run #{latest.run_id}, {dateTime(latest.started_at)}</Link> : undefined}>
            {latest ? (
              <FigureRow>
                <Figure label="Catalogue completeness" value={pct(latest.completeness_rate)} tone={rateTone(latest.completeness_rate)} note={latest.expected_records ? `Source lists ${int(latest.expected_records)} products` : undefined} />
                <Figure label="Validation pass rate" value={pct(latest.validation_success_rate)} tone={rateTone(latest.validation_success_rate)} note={`${int(latest.records_valid)} of ${int(latest.records_extracted)} records`} />
                <Figure label="Page fetch success" value={pct(latest.extraction_success_rate)} tone={rateTone(latest.extraction_success_rate)} note={`${int(latest.requests_failed)} failed requests`} />
                <Figure label="Rejected records" value={int(latest.records_invalid + latest.parse_failures)} tone={latest.records_invalid + latest.parse_failures ? "bad" : undefined} note={`${int(latest.parse_failures)} unparseable pages`} />
              </FigureRow>
            ) : (
              <p className="border-y border-rule py-5 text-sm text-muted">Only sample runs so far. Completeness is measured on full runs.</p>
            )}
          </Panel>

          <div className="mb-10 grid gap-10 xl:grid-cols-2 xl:gap-8">
            <Panel title="Field completeness" aside={`${int(d.products_total)} products`}>
              <ul className="space-y-3.5">
                {d.field_completeness.map((f) => (
                  <li key={f.field} className="grid grid-cols-[minmax(0,130px)_1fr_150px] items-center gap-4 text-sm">
                    <span>{fieldLabel[f.field] ?? f.field}</span>
                    <Meter rate={f.rate} tone={f.rate === null ? "quiet" : f.rate >= 0.999 ? "pass" : f.rate >= 0.95 ? "warn" : "bad"} label={`${fieldLabel[f.field] ?? f.field} completeness`} />
                    <span className="whitespace-nowrap text-right tabular-nums text-muted">
                      {pct(f.rate)} <span className="text-faint">({int(f.total - f.present)} missing)</span>
                    </span>
                  </li>
                ))}
              </ul>
              <p className="mt-5 border-t border-rule pt-4 text-sm text-muted">
                Duplicate product URLs in the catalogue: <span className={d.duplicate_product_urls ? "text-bad" : "text-ink"}>{int(d.duplicate_product_urls)}</span>. Products are unique per source and UPC by database constraint.
              </p>
            </Panel>

            <Panel title="Validation pass rate by run" aside="Last 20 completed runs">
              {d.runs.length ? (
                <>
                  <RateColumns items={d.runs.map((r) => ({ key: String(r.run_id), label: `#${r.run_id}`, rate: r.validation_success_rate, href: `/app/runs/${r.run_id}`, muted: r.sample }))} />
                  <p className="mt-3 text-xs text-faint">Faded columns are sample runs. Green is 100%, amber is 95% or more, red is below that.</p>
                </>
              ) : (
                <p className="text-sm text-muted">No completed runs yet.</p>
              )}
            </Panel>
          </div>

          <div className="grid gap-10 xl:grid-cols-[1fr_1.6fr] xl:gap-8">
            <Panel title="Failures by type" aside={`${int(totalRejections)} across all runs`}>
              {d.rejections_by_type.length === 0 ? (
                <p className="text-sm text-muted">No fetch, parse, validation or save failures have been recorded.</p>
              ) : (
                <ul className="divide-y divide-rule/70 text-sm">
                  {d.rejections_by_type.map((r) => (
                    <li key={r.key} className="flex justify-between py-2">
                      <span>{eventLabel(r.key)}</span>
                      <span className="tabular-nums text-bad">{int(r.count)}</span>
                    </li>
                  ))}
                </ul>
              )}
            </Panel>
            <Panel title="Most recent errors" flush>
              {d.recent_rejections.length === 0 ? (
                <Empty title="No errors recorded" />
              ) : (
                <ul className="divide-y divide-rule/70 text-sm">
                  {d.recent_rejections.map((e) => (
                    <li key={e.id} className="px-5 py-3">
                      <p className="text-bad">{eventLabel(e.event_type)}</p>
                      <p className="mt-0.5 text-muted">{e.message}</p>
                      {e.url && <p className="mt-0.5 truncate text-xs text-faint">{e.url}</p>}
                    </li>
                  ))}
                </ul>
              )}
            </Panel>
          </div>
        </>
      )}
    </>
  );
}
