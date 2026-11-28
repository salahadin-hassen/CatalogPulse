import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";
import { AppRoutes } from "../App";
import type { Overview, Page, ProductOut, RunDetail, RunSummary } from "../api";

type Handler = (url: URL, init?: RequestInit) => { status?: number; body: unknown } | undefined;

/** Routes fetch() calls by pathname; records every call for assertions. */
export function mockApi(routes: Record<string, unknown | Handler>) {
  const calls: { url: URL; init?: RequestInit }[] = [];
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), "http://localhost");
    calls.push({ url, init });
    const key = `${init?.method ?? "GET"} ${url.pathname}`;
    const route = routes[key] ?? routes[url.pathname];
    let result: { status?: number; body: unknown } | undefined;
    if (typeof route === "function") result = (route as Handler)(url, init);
    else if (route !== undefined) result = { body: route };
    if (!result) return new Response(JSON.stringify({ detail: "not found" }), { status: 404 });
    return new Response(JSON.stringify(result.body), {
      status: result.status ?? 200,
      headers: { "Content-Type": "application/json" },
    });
  });
  vi.stubGlobal("fetch", fetchMock);
  return calls;
}

export function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AppRoutes />
    </MemoryRouter>,
  );
}

export const page = <T,>(items: T[], extra: Partial<Page<T>> = {}): Page<T> => ({
  items,
  total: items.length,
  page: 1,
  page_size: 25,
  pages: items.length ? 1 : 0,
  ...extra,
});

export function run(overrides: Partial<RunDetail> = {}): RunDetail {
  const base: RunSummary = {
    id: 7,
    source_slug: "books_toscrape",
    status: "succeeded",
    started_at: "2026-11-28T14:00:00Z",
    finished_at: "2026-11-28T14:05:00Z",
    duration_ms: 300000,
    expected_records: 1000,
    pages_discovered: 1050,
    pages_fetched: 1050,
    records_valid: 1000,
    records_invalid: 0,
    records_inserted: 0,
    records_updated: 2,
    records_unchanged: 998,
    requests_failed: 0,
    price_changes: 1,
    availability_changes: 1,
    sample: false,
    error_summary: null,
  };
  return {
    ...base,
    source_name: "Books to Scrape",
    config_snapshot: {},
    requests_made: 1051,
    retries: 0,
    avg_request_ms: 250,
    parse_failures: 0,
    records_extracted: 1000,
    records_duplicate: 0,
    records_failed_persist: 0,
    snapshots_created: 1000,
    extraction_success_rate: 1,
    validation_success_rate: 1,
    completeness_rate: 1,
    progress: null,
    elapsed_ms: 300000,
    ...overrides,
  };
}

export function product(overrides: Partial<ProductOut> = {}): ProductOut {
  return {
    id: 1,
    source_slug: "books_toscrape",
    external_id: "a897fe39b1053632",
    title: "A Light in the Attic",
    price: "51.77",
    currency: "GBP",
    availability: "in_stock",
    stock_quantity: 22,
    rating: 3,
    category: "Poetry",
    product_url: "https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html",
    image_url: null,
    first_seen_at: "2026-11-28T14:00:00Z",
    last_seen_at: "2026-11-28T14:20:00Z",
    ...overrides,
  };
}

export function emptyOverview(): Overview {
  return {
    products_total: 0,
    products_in_stock: 0,
    categories_total: 0,
    sources_total: 0,
    snapshots_total: 0,
    avg_price: null,
    currency: null,
    runs_total: 0,
    runs_by_status: [],
    price_changes_total: 0,
    availability_changes_total: 0,
    last_run: null,
    last_successful_run: null,
    active_runs: [],
    recent_runs: [],
    recent_changes: [],
    trend: [],
  };
}
