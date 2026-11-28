import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { ExportLinks } from "../components/ExportMenu";
import { Empty, ErrorState, Loading, PageHeader, Pager, Panel } from "../components/ui";
import { availabilityLabel, dateTime, int, money, signedMoney } from "../format";
import { useResource } from "../hooks";

export function ChangesPage() {
  const [sp, setSp] = useSearchParams();
  const page = Number(sp.get("page") ?? 1) || 1;
  const kind = sp.get("kind") ?? "any";
  const runId = sp.get("run_id") ?? "";
  const params = { kind: kind === "any" ? undefined : kind, run_id: runId || undefined };
  const changes = useResource(() => api.changes({ ...params, page, page_size: 25 }), [kind, runId, page]);
  const runs = useResource(() => api.runs({ page_size: 50 }), []);

  const update = (k: string, v: string) => {
    const next = new URLSearchParams(sp);
    if (v && v !== "any") next.set(k, v);
    else next.delete(k);
    if (k !== "page") next.delete("page");
    setSp(next);
  };

  return (
    <>
      <PageHeader
        title="Price monitoring"
        intro="Each row is an observation where a product's price or stock status differed from the run before. Nothing is inferred between runs."
        actions={<ExportLinks kind="changes" params={params} count={changes.data?.total} />}
      />
      <Panel
        flush
        title={
          <div className="flex flex-wrap items-center gap-3 text-sm font-normal">
            <div role="group" aria-label="Change type" className="inline-flex rounded-md border border-rule p-0.5">
              {[
                ["any", "All changes"],
                ["price", "Price"],
                ["availability", "Stock"],
              ].map(([v, label]) => (
                <button
                  key={v}
                  aria-pressed={kind === v}
                  onClick={() => update("kind", v!)}
                  className={`rounded px-3 py-1 ${kind === v ? "bg-raised text-ink" : "text-muted hover:text-ink"}`}
                >
                  {label}
                </button>
              ))}
            </div>
            <label className="flex items-center gap-2">
              <span className="text-muted">Run</span>
              <select className="field h-8" value={runId} onChange={(e) => update("run_id", e.target.value)}>
                <option value="">Any run</option>
                {runs.data?.items.map((r) => (
                  <option key={r.id} value={r.id}>
                    #{r.id}, {dateTime(r.started_at)}
                  </option>
                ))}
              </select>
            </label>
          </div>
        }
        aside={changes.data ? `${int(changes.data.total)} changes` : undefined}
      >
        {changes.error ? (
          <ErrorState error={changes.error} onRetry={changes.reload} />
        ) : !changes.data ? (
          <Loading label="Loading changes" />
        ) : changes.data.total === 0 ? (
          <Empty title="No changes recorded for this view">
            {runId || kind !== "any"
              ? "Try another run or change type."
              : "Changes appear once a later run observes a different price or stock status. A static source can go many runs without one."}
          </Empty>
        ) : (
          <>
            <div className="overflow-x-auto">
              <table className="table-cp">
                <thead>
                  <tr>
                    <th>Product</th>
                    <th>Run</th>
                    <th>Observed</th>
                    <th className="text-right">Was</th>
                    <th className="text-right">Now</th>
                    <th className="text-right">Change</th>
                    <th>Stock status</th>
                  </tr>
                </thead>
                <tbody>
                  {changes.data.items.map((c) => {
                    const priceChanged = c.changed_fields.includes("price");
                    const delta = Number(c.price_delta);
                    return (
                      <tr key={c.snapshot_id}>
                        <td className="max-w-[360px]">
                          <Link to={`/app/products/${c.product_id}`} className="font-medium hover:text-accent">
                            {c.title}
                          </Link>
                          <span className="block text-xs text-faint">{c.category}</span>
                        </td>
                        <td>
                          <Link to={`/app/runs/${c.run_id}`} className="text-accent hover:underline">
                            #{c.run_id}
                          </Link>
                        </td>
                        <td className="whitespace-nowrap text-muted">{dateTime(c.observed_at)}</td>
                        <td className="text-right tabular-nums text-muted">{priceChanged ? money(c.previous_price, c.currency) : "—"}</td>
                        <td className="text-right tabular-nums">{money(c.price, c.currency)}</td>
                        <td className={`text-right font-medium tabular-nums ${!priceChanged ? "text-faint" : delta > 0 ? "text-bad" : "text-ok"}`}>
                          {priceChanged ? (
                            <>
                              {signedMoney(c.price_delta, c.currency)}
                              {c.previous_price && Number(c.previous_price) > 0 && (
                                <span className="ml-1 text-xs font-normal text-muted">({((delta / Number(c.previous_price)) * 100).toFixed(1)}%)</span>
                              )}
                            </>
                          ) : (
                            "—"
                          )}
                        </td>
                        <td className="whitespace-nowrap">
                          {c.changed_fields.includes("availability") ? (
                            <span>
                              <span className="text-muted">{availabilityLabel[c.previous_availability ?? "unknown"]}</span> to{" "}
                              <span className={c.availability === "in_stock" ? "text-ok" : "text-bad"}>{availabilityLabel[c.availability]}</span>
                            </span>
                          ) : (
                            <span className="text-faint">Unchanged</span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <Pager page={changes.data.page} pages={changes.data.pages} total={changes.data.total} pageSize={changes.data.page_size} onPage={(p) => update("page", String(p))} noun="changes" />
          </>
        )}
      </Panel>
    </>
  );
}
