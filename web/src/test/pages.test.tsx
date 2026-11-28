import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { SourceOut } from "../api";
import { emptyOverview, mockApi, page, product, renderAt, run } from "./helpers";

const noRuns = { "/api/runs": page([]) };

function source(overrides: Partial<SourceOut> = {}): SourceOut {
  return {
    slug: "books_toscrape",
    name: "Books to Scrape",
    base_url: "https://books.toscrape.com/",
    source_type: "static_html",
    status: "active",
    allowed_hosts: ["books.toscrape.com"],
    min_interval_s: 0.25,
    concurrency: 4,
    terms: "Practice site.",
    registered: true,
    product_count: 1000,
    run_count: 4,
    last_run: null,
    active_run_id: null,
    ...overrides,
  };
}

describe("Overview", () => {
  it("shows an honest empty state when nothing has run", async () => {
    mockApi({ ...noRuns, "/api/overview": emptyOverview() });
    renderAt("/app");
    expect(await screen.findByText("No extraction has run yet")).toBeInTheDocument();
    expect(screen.queryByText("Products tracked")).not.toBeInTheDocument();
  });

  it("renders figures straight from the API", async () => {
    const r = run({ id: 4 });
    mockApi({
      ...noRuns,
      "/api/overview": {
        ...emptyOverview(),
        products_total: 1000,
        products_in_stock: 999,
        categories_total: 50,
        avg_price: "35.07",
        currency: "GBP",
        runs_total: 4,
        runs_by_status: [{ key: "succeeded", count: 4 }],
        price_changes_total: 1,
        snapshots_total: 3020,
        last_run: r,
        recent_runs: [r],
        trend: [{ run_id: 4, started_at: r.started_at, status: "succeeded", duration_ms: 1, records_valid: 1000, records_inserted: 0, records_updated: 2, price_changes: 1, availability_changes: 1, sample: false }],
      },
    });
    renderAt("/app");
    expect(await screen.findByText("£35.07")).toBeInTheDocument();
    expect(screen.getByText("3,020")).toBeInTheDocument();
    expect(screen.getByText("1 not in stock")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Run 4, succeeded, 1000 records/ })).toHaveAttribute("href", "/app/runs/4");
  });

  it("explains when the API can't be reached", async () => {
    mockApi({});
    globalThis.fetch = (() => Promise.reject(new TypeError("Failed to fetch"))) as typeof fetch;
    renderAt("/app");
    expect(await screen.findByText(/Can't reach the CatalogPulse API/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Retry/ })).toBeInTheDocument();
  });
});

describe("Data sources", () => {
  it("starts a sample extraction and opens the run", async () => {
    const calls = mockApi({
      ...noRuns,
      "/api/sources": [source()],
      "POST /api/sources/books_toscrape/runs": () => ({ status: 202, body: { run_id: 9, status: "running" } }),
      "/api/runs/9": run({ id: 9, status: "running", finished_at: null, duration_ms: null, pages_discovered: 40, pages_fetched: 10, progress: 0.25 }),
      "/api/runs/9/events": page([]),
    });
    renderAt("/app/sources");
    const user = userEvent.setup();
    await user.selectOptions(await screen.findByLabelText("Scope"), "1");
    await user.click(screen.getByRole("button", { name: /Start extraction/ }));

    const post = calls.find((c) => c.init?.method === "POST");
    expect(post?.url.pathname).toBe("/api/sources/books_toscrape/runs");
    expect(JSON.parse(String(post?.init?.body))).toEqual({ max_pages: 1 });
    expect(await screen.findByRole("heading", { name: "Run #9" })).toBeInTheDocument();
    expect(await screen.findByText("Extraction in progress")).toBeInTheDocument();
    expect(screen.getByRole("meter", { name: "Pages fetched" })).toHaveAttribute("aria-valuenow", "25");
  });

  it("shows the API's refusal when a run is already going", async () => {
    mockApi({
      ...noRuns,
      "/api/sources": [source()],
      "POST /api/sources/books_toscrape/runs": () => ({ status: 409, body: { detail: "an extraction for this source is already in progress" } }),
    });
    renderAt("/app/sources");
    await userEvent.click(await screen.findByRole("button", { name: /Start extraction/ }));
    expect(await screen.findByRole("alert")).toHaveTextContent("already in progress");
  });

  it("offers to watch the active run instead of starting another", async () => {
    mockApi({ ...noRuns, "/api/sources": [source({ active_run_id: 12 })] });
    renderAt("/app/sources");
    expect(await screen.findByRole("link", { name: "Watch run #12" })).toHaveAttribute("href", "/app/runs/12");
    expect(screen.queryByRole("button", { name: /Start extraction/ })).not.toBeInTheDocument();
  });
});

describe("Product explorer", () => {
  it("sends search, filters and sort to the API and builds export links", async () => {
    const calls = mockApi({
      ...noRuns,
      "/api/products/categories": [{ key: "Poetry", count: 19 }],
      "/api/products": (url: URL) => ({ body: page(url.searchParams.get("q") === "attic" ? [product()] : [product(), product({ id: 2, title: "Soumission", price: "50.10" })]) }),
    });
    renderAt("/app/products");
    const user = userEvent.setup();
    expect(await screen.findByText("Soumission")).toBeInTheDocument();

    await user.type(screen.getByPlaceholderText("Search titles or exact UPC"), "attic");
    await user.click(screen.getByRole("button", { name: "Search" }));
    await waitFor(() => expect(screen.queryByText("Soumission")).not.toBeInTheDocument());

    await user.selectOptions(screen.getByLabelText("Category"), "Poetry");
    await user.click(screen.getByRole("button", { name: /Price/ }));
    await waitFor(() => {
      const last = calls.filter((c) => c.url.pathname === "/api/products").at(-1)!.url.searchParams;
      expect(Object.fromEntries(last)).toMatchObject({ q: "attic", category: "Poetry", sort: "price", order: "asc", page: "1" });
    });
    const csv = screen.getByRole("link", { name: /CSV/ });
    expect(csv.getAttribute("href")).toMatch(/^\/api\/exports\/products\.csv\?/);
    expect(csv.getAttribute("href")).toContain("q=attic");
    expect(csv.getAttribute("href")).toContain("category=Poetry");
  });

  it("distinguishes 'no matches' from 'no data'", async () => {
    mockApi({ ...noRuns, "/api/products/categories": [], "/api/products": page([]) });
    renderAt("/app/products?availability=out_of_stock");
    expect(await screen.findByText("No products match these filters")).toBeInTheDocument();
  });
});

describe("Run detail", () => {
  it("explains a partial run and lists its errors", async () => {
    mockApi({
      ...noRuns,
      "/api/runs/5": run({ id: 5, status: "partial", requests_failed: 1, error_summary: "1 request(s) failed" }),
      "/api/runs/5/events": page([
        { id: 1, occurred_at: "2026-11-28T14:01:00Z", event_type: "fetch_failed_http", level: "error", url: "https://books.toscrape.com/x", message: "HTTP 503", context: { status: 503 } },
      ]),
    });
    renderAt("/app/runs/5");
    expect(await screen.findByText("Why this run is partial")).toBeInTheDocument();
    expect(screen.getByText("1 request(s) failed")).toBeInTheDocument();
    const table = await screen.findByRole("table");
    expect(within(table).getByText("HTTP error")).toBeInTheDocument();
    expect(within(table).getByText("HTTP 503")).toBeInTheDocument();
  });
});

describe("Price monitoring", () => {
  it("lists real changes with direction and filters by type", async () => {
    const calls = mockApi({
      "/api/runs": page([]),
      "/api/changes": page([
        { snapshot_id: 1, run_id: 4, observed_at: "2026-11-28T14:19:00Z", product_id: 1, external_id: "a", title: "A Light in the Attic", category: "Poetry", changed_fields: ["price"], price: "51.77", previous_price: "56.77", price_delta: "-5.00", currency: "GBP", availability: "in_stock", previous_availability: null },
      ]),
    });
    renderAt("/app/changes");
    expect(await screen.findByText("−£5.00")).toBeInTheDocument();
    expect(screen.getByText("£56.77")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Stock" }));
    await waitFor(() => expect(calls.filter((c) => c.url.pathname === "/api/changes").at(-1)!.url.searchParams.get("kind")).toBe("availability"));
    expect(screen.getByRole("link", { name: /JSON/ }).getAttribute("href")).toBe("/api/exports/changes.json?kind=availability");
  });
});
