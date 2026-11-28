import { ArrowDown, ArrowUp, ExternalLink, Search, Star, X } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { PriceHistory } from "../components/charts";
import { ExportLinks } from "../components/ExportMenu";
import { Empty, ErrorState, Figure, Loading, PageHeader, Pager, Panel } from "../components/ui";
import { availabilityLabel, dateTime, int, money, signedMoney } from "../format";
import { useResource } from "../hooks";

const FILTER_KEYS = ["q", "category", "availability", "min_price", "max_price", "min_rating", "sort", "order"] as const;
type SortKey = "title" | "price" | "rating" | "category" | "stock_quantity" | "last_seen_at";

function Stars({ n }: { n: number | null }) {
  if (n === null) return <span className="text-faint">—</span>;
  return (
    <span className="inline-flex items-center gap-0.5" aria-label={`${n} of 5 stars`} title={`${n} of 5`}>
      {Array.from({ length: 5 }, (_, i) => (
        <Star key={i} aria-hidden className={`size-3.5 ${i < n ? "fill-warn text-warn" : "text-rule-strong"}`} />
      ))}
    </span>
  );
}

function AvailabilityTag({ value, qty }: { value: string; qty?: number | null }) {
  const cls = value === "in_stock" ? "text-ink" : value === "out_of_stock" ? "text-bad" : "text-muted";
  return (
    <span className={cls}>
      {availabilityLabel[value] ?? value}
      {value === "in_stock" && qty !== null && qty !== undefined && <span className="text-faint"> ({qty})</span>}
    </span>
  );
}

export function ProductsPage() {
  const [sp, setSp] = useSearchParams();
  const page = Number(sp.get("page") ?? 1) || 1;
  const filters = Object.fromEntries(FILTER_KEYS.map((k) => [k, sp.get(k) ?? undefined])) as Record<(typeof FILTER_KEYS)[number], string | undefined>;
  const sort = (filters.sort ?? "title") as SortKey;
  const order = filters.order ?? "asc";
  const [q, setQ] = useState(filters.q ?? "");
  useEffect(() => setQ(filters.q ?? ""), [filters.q]);

  const key = sp.toString();
  const products = useResource(() => api.products({ ...filters, page, page_size: 25 }), [key]);
  const cats = useResource(api.categories, []);

  const update = (patch: Record<string, string | undefined>) => {
    const next = new URLSearchParams(sp);
    for (const [k, v] of Object.entries(patch)) {
      if (v) next.set(k, v);
      else next.delete(k);
    }
    if (!("page" in patch)) next.delete("page");
    setSp(next);
  };
  const toggleSort = (k: SortKey) => update({ sort: k, order: sort === k && order === "asc" ? "desc" : "asc" });
  const active = FILTER_KEYS.filter((k) => k !== "sort" && k !== "order" && filters[k]).length;

  const SortHead = ({ k, children, right }: { k: SortKey; children: string; right?: boolean }) => (
    <th className={right ? "text-right" : ""} aria-sort={sort === k ? (order === "asc" ? "ascending" : "descending") : "none"}>
      <button className={`inline-flex items-center gap-1 hover:text-ink ${sort === k ? "text-ink" : ""}`} onClick={() => toggleSort(k)}>
        {children}
        {sort === k && (order === "asc" ? <ArrowUp aria-hidden className="size-3" /> : <ArrowDown aria-hidden className="size-3" />)}
      </button>
    </th>
  );

  return (
    <>
      <PageHeader
        title="Product explorer"
        intro="The current state of every product, as last observed. Filters stay in the address bar, so a view can be shared."
        actions={<ExportLinks kind="products" params={filters} count={products.data?.total} />}
      />

      <form
        role="search"
        className="mb-5 grid gap-3 md:grid-cols-2 xl:grid-cols-[2fr_1.2fr_1fr_0.7fr_0.7fr_0.9fr_auto]"
        onSubmit={(e) => {
          e.preventDefault();
          update({ q: q.trim() || undefined });
        }}
      >
        <label className="relative block">
          <span className="sr-only">Search titles or UPC</span>
          <Search aria-hidden className="pointer-events-none absolute left-3 top-2.5 size-4 text-faint" />
          <input className="field w-full pl-9" placeholder="Search titles or exact UPC" value={q} onChange={(e) => setQ(e.target.value)} maxLength={200} />
        </label>
        <label className="block">
          <span className="sr-only">Category</span>
          <select className="field w-full" value={filters.category ?? ""} onChange={(e) => update({ category: e.target.value || undefined })}>
            <option value="">All categories</option>
            {cats.data?.map((c) => (
              <option key={c.key} value={c.key}>
                {c.key} ({c.count})
              </option>
            ))}
          </select>
        </label>
        <label className="block">
          <span className="sr-only">Availability</span>
          <select className="field w-full" value={filters.availability ?? ""} onChange={(e) => update({ availability: e.target.value || undefined })}>
            <option value="">Any availability</option>
            <option value="in_stock">In stock</option>
            <option value="out_of_stock">Out of stock</option>
            <option value="unknown">Unknown</option>
          </select>
        </label>
        <PriceInput label="Min price" value={filters.min_price} onCommit={(v) => update({ min_price: v })} />
        <PriceInput label="Max price" value={filters.max_price} onCommit={(v) => update({ max_price: v })} />
        <label className="block">
          <span className="sr-only">Minimum rating</span>
          <select className="field w-full" value={filters.min_rating ?? ""} onChange={(e) => update({ min_rating: e.target.value || undefined })}>
            <option value="">Any rating</option>
            {[5, 4, 3, 2, 1].map((n) => (
              <option key={n} value={n}>
                {n === 5 ? "5 stars" : `${n}+ stars`}
              </option>
            ))}
          </select>
        </label>
        <div className="flex gap-2">
          <button type="submit" className="btn-primary">
            Search
          </button>
          {active > 0 && (
            <button type="button" className="btn-quiet" onClick={() => setSp({})} aria-label="Clear all filters">
              <X aria-hidden className="size-4" /> Clear
            </button>
          )}
        </div>
      </form>

      <Panel flush>
        {products.error ? (
          <ErrorState error={products.error} onRetry={products.reload} />
        ) : !products.data ? (
          <Loading label="Loading products" />
        ) : products.data.total === 0 ? (
          <Empty title={active ? "No products match these filters" : "No products stored yet"}>
            {active ? "Loosen or clear the filters." : <Link className="text-accent hover:underline" to="/app/sources">Run an extraction to collect products.</Link>}
          </Empty>
        ) : (
          <div className={products.loading ? "opacity-60 transition-opacity" : ""} aria-busy={products.loading}>
            <div className="overflow-x-auto">
              <table className="table-cp">
                <thead>
                  <tr>
                    <SortHead k="title">Title</SortHead>
                    <SortHead k="category">Category</SortHead>
                    <SortHead k="price" right>Price</SortHead>
                    <th>Availability</th>
                    <SortHead k="rating">Rating</SortHead>
                    <SortHead k="last_seen_at">Last seen</SortHead>
                  </tr>
                </thead>
                <tbody>
                  {products.data.items.map((p) => (
                    <tr key={p.id}>
                      <td className="max-w-[420px]">
                        <Link to={`/app/products/${p.id}`} className="flex items-center gap-3 hover:text-accent">
                          {p.image_url ? (
                            <img src={p.image_url} alt="" loading="lazy" className="h-10 w-7 shrink-0 rounded-sm bg-raised object-cover" />
                          ) : (
                            <span className="h-10 w-7 shrink-0 rounded-sm bg-raised" />
                          )}
                          <span className="min-w-0">
                            <span className="line-clamp-2 font-medium">{p.title}</span>
                            <span className="text-xs text-faint">{p.external_id}</span>
                          </span>
                        </Link>
                      </td>
                      <td className="text-muted">{p.category ?? "—"}</td>
                      <td className="text-right font-medium tabular-nums">{money(p.price, p.currency)}</td>
                      <td className="whitespace-nowrap"><AvailabilityTag value={p.availability} qty={p.stock_quantity} /></td>
                      <td><Stars n={p.rating} /></td>
                      <td className="whitespace-nowrap text-muted">{dateTime(p.last_seen_at)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pager page={products.data.page} pages={products.data.pages} total={products.data.total} pageSize={products.data.page_size} onPage={(p) => update({ page: String(p) })} noun="products" />
          </div>
        )}
      </Panel>
    </>
  );
}

function PriceInput({ label, value, onCommit }: { label: string; value?: string; onCommit: (v: string | undefined) => void }) {
  const [v, setV] = useState(value ?? "");
  useEffect(() => setV(value ?? ""), [value]);
  const commit = () => {
    const t = v.trim();
    if (t === (value ?? "")) return;
    onCommit(t && Number(t) >= 0 ? t : undefined);
  };
  return (
    <label className="block">
      <span className="sr-only">{label}</span>
      <input
        className="field w-full"
        inputMode="decimal"
        type="number"
        min={0}
        step="0.01"
        placeholder={label}
        value={v}
        onChange={(e) => setV(e.target.value)}
        onBlur={commit}
        onKeyDown={(e) => {
          if (e.key === "Enter") {
            e.preventDefault();
            commit();
          }
        }}
      />
    </label>
  );
}

export function ProductDetailPage() {
  const id = Number(useParams().id);
  const product = useResource(() => api.product(id), [id]);
  const p = product.data;
  if (!p) {
    return (
      <>
        <PageHeader title="Product" />
        <Panel>{product.error ? <ErrorState error={product.error} onRetry={product.reload} /> : <Loading />}</Panel>
      </>
    );
  }
  const changes = p.history.filter((h) => h.changed_fields.some((f) => f === "price" || f === "availability"));
  const first = p.history[0];

  return (
    <>
      <p className="mb-3 text-sm">
        <Link to="/app/products" className="text-muted hover:text-accent">
          Product explorer
        </Link>
      </p>
      <div className="mb-7 flex flex-wrap gap-6">
        {p.image_url && <img src={p.image_url} alt={`Cover of ${p.title}`} className="h-44 w-auto rounded-md border border-rule bg-raised" />}
        <div className="min-w-0 max-w-2xl flex-1">
          <h1 className="text-[2.25rem] leading-tight font-semibold tracking-[-0.03em]">{p.title}</h1>
          <p className="mt-2 text-muted">
            {p.category ?? "Uncategorised"}, UPC {p.external_id}
          </p>
          <dl className="mt-5 grid grid-cols-2 gap-6 sm:grid-cols-4">
            <Figure label="Current price" value={money(p.price, p.currency)} />
            <Figure label="Availability" value={<AvailabilityTag value={p.availability} />} note={p.stock_quantity !== null ? `${p.stock_quantity} in stock` : undefined} />
            <Figure label="Rating" value={<Stars n={p.rating} />} />
            <Figure label="Observations" value={int(p.history.length)} note={`First seen in run #${p.first_seen_run_id ?? "—"}`} />
          </dl>
          <a href={p.product_url} target="_blank" rel="noreferrer" className="mt-5 inline-flex items-center gap-1.5 text-sm text-accent hover:underline">
            View the source page <ExternalLink aria-hidden className="size-3.5" />
          </a>
        </div>
      </div>

      <div className="grid gap-10 xl:grid-cols-[1fr_1fr] xl:gap-8">
        <Panel title="Price by run" aside={first ? `${p.history.length} observations since ${dateTime(first.observed_at)}` : undefined}>
          {p.history.length ? <PriceHistory history={p.history} currency={p.currency} /> : <Empty title="No observations recorded" />}
          {p.history.length > 0 && changes.length === 0 && <p className="mt-3 text-sm text-muted">The price and stock status have not changed across any run.</p>}
        </Panel>
        <Panel title="Observation history" flush>
          <div className="max-h-[340px] overflow-auto">
            <table className="table-cp">
              <thead>
                <tr>
                  <th>Run</th>
                  <th>Observed</th>
                  <th className="text-right">Price</th>
                  <th>Availability</th>
                  <th>Change</th>
                </tr>
              </thead>
              <tbody>
                {[...p.history].reverse().map((h) => {
                  const priceDelta = h.previous_price !== null ? (Number(h.price) - Number(h.previous_price)).toFixed(2) : null;
                  return (
                    <tr key={h.run_id}>
                      <td>
                        <Link to={`/app/runs/${h.run_id}`} className="text-accent hover:underline">
                          #{h.run_id}
                        </Link>
                      </td>
                      <td className="whitespace-nowrap text-muted">{dateTime(h.observed_at)}</td>
                      <td className="text-right tabular-nums">{money(h.price, h.currency)}</td>
                      <td className="whitespace-nowrap"><AvailabilityTag value={h.availability} qty={h.stock_quantity} /></td>
                      <td className="whitespace-nowrap text-sm">
                        {h.changed_fields.includes("__new__") ? (
                          <span className="text-accent">First seen</span>
                        ) : h.changed_fields.length === 0 ? (
                          <span className="text-faint">No change</span>
                        ) : (
                          <span className="text-warn">
                            {[
                              h.changed_fields.includes("price") && `price ${signedMoney(priceDelta, h.currency)}`,
                              h.changed_fields.includes("availability") && `was ${availabilityLabel[h.previous_availability ?? "unknown"]?.toLowerCase()}`,
                              h.changed_fields.filter((f) => !["price", "availability"].includes(f)).join(", "),
                            ]
                              .filter(Boolean)
                              .join("; ")}
                          </span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Panel>
      </div>

      {p.description && (
        <Panel title="Description" className="mt-10">
          <p className="max-w-[72ch] leading-relaxed text-muted">{p.description}</p>
        </Panel>
      )}
    </>
  );
}
