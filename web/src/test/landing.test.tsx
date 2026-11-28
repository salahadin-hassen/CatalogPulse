import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { emptyOverview, mockApi, page, renderAt, run } from "./helpers";

function overview(n: Partial<ReturnType<typeof emptyOverview>> = {}) {
  return { ...emptyOverview(), products_total: 1000, runs_total: 6, snapshots_total: 4040, price_changes_total: 1, availability_changes_total: 1, ...n };
}

describe("Landing page", () => {
  it("is the public home page and links into the dashboard", async () => {
    mockApi({ "/api/overview": overview(), "/api/runs": page([]), "/api/products/categories": [] });
    renderAt("/");
    expect(screen.getByRole("heading", { level: 1, name: "Structured intelligence." })).toBeInTheDocument();
    const nav = screen.getAllByRole("navigation", { name: "Site" })[0]!;
    expect(within(nav).getByRole("link", { name: "How it works" })).toHaveAttribute("href", "#how");
    expect(within(nav).getByRole("link", { name: "Engineering" })).toHaveAttribute("href", "#engineering");
    expect(screen.getByRole("link", { name: /Open dashboard/ })).toHaveAttribute("href", "/app");
    // one "open dashboard" action, in the header; every other link goes somewhere specific
    expect(screen.getAllByRole("link", { name: /open (the )?dashboard/i })).toHaveLength(1);
    expect(screen.getByRole("link", { name: "Run a live extraction" })).toHaveAttribute("href", "/app/sources");
    expect(screen.getByRole("link", { name: "See how it works" })).toHaveAttribute("href", "#how");
    expect(screen.getByRole("link", { name: "Start a sample run" })).toHaveAttribute("href", "/app/sources");
    expect(screen.getByRole("link", { name: "See all runs" })).toHaveAttribute("href", "/app/runs");
    expect(screen.getByRole("link", { name: "Browse the products" })).toHaveAttribute("href", "/app/products");
    expect(screen.getByRole("heading", { name: "Demonstrated in the open" })).toBeInTheDocument();
  });

  it("fills the strip, the catalogue form and the stages from live data", async () => {
    mockApi({
      "/api/overview": overview(),
      "/api/runs": page([run({ id: 5, sample: true }), run({ id: 6 })]),
      "/api/runs/6": run({ id: 6, pages_fetched: 1050, pages_discovered: 1050, snapshots_created: 1000 }),
      "/api/products/categories": [
        { key: "Poetry", count: 19 },
        { key: "Default", count: 152 },
      ],
    });
    renderAt("/");
    expect(await screen.findByText("4,040")).toBeInTheDocument(); // observations in the strip
    expect(await screen.findByText("1,050 pages")).toBeInTheDocument();
    expect(screen.getByText(/latest full run: #6,/)).toBeInTheDocument(); // the sample run is skipped
    expect(screen.getByText(/2 categories, each as wide as its number of books, from 19 to 152 \(Default\)/)).toBeInTheDocument();
    // the strip's figures lead to their source
    expect(screen.getByRole("link", { name: "4,040" })).toHaveAttribute("href", "/app/changes");
    expect(screen.getByRole("link", { name: /Succeeded,/ })).toHaveAttribute("href", "/app/runs/6");
    // screen readers get the form as a table
    const table = screen.getByRole("table", { name: /Books per category/ });
    expect(within(table).getByRole("rowheader", { name: "Default" })).toBeInTheDocument();
  });

  it("never shows 'none yet' while loading", async () => {
    mockApi({ "/api/overview": overview(), "/api/runs": page([]), "/api/products/categories": [] });
    renderAt("/");
    expect(screen.queryByText("Not yet extracted")).not.toBeInTheDocument();
    expect(screen.getAllByText("…").length).toBeGreaterThan(0);
    expect(await screen.findByText("1,000 tracked")).toBeInTheDocument();
  });

  it("reads out a category on hover and opens it in the explorer on click", async () => {
    mockApi({
      "/api/overview": overview(),
      "/api/runs": page([]),
      "/api/products/categories": [
        { key: "Poetry", count: 19 },
        { key: "Default", count: 152 },
      ],
      "/api/products": page([]),
    });
    const { container } = renderAt("/");
    await screen.findByText(/2 categories/);
    const rows = container.querySelectorAll("figure svg g");
    await userEvent.hover(rows[0]!);
    const readout = container.querySelector("figcaption")!;
    expect(within(readout as HTMLElement).getByText("Poetry")).toBeInTheDocument();
    expect(within(readout as HTMLElement).getByText(/19 books\. Click to open in the product explorer\./)).toBeInTheDocument();
    await userEvent.click(rows[0]!);
    expect(await screen.findByRole("heading", { name: "Product explorer" })).toBeInTheDocument();
  });

  it("shows no figures at all when the API is unreachable", async () => {
    mockApi({});
    globalThis.fetch = (() => Promise.reject(new TypeError("Failed to fetch"))) as typeof fetch;
    renderAt("/");
    await waitFor(() => expect(screen.getByText("Not yet extracted")).toBeInTheDocument());
    expect(screen.getByText("The catalogue appears here once this instance has extracted it.")).toBeInTheDocument();
    expect(screen.queryByRole("table", { name: /Books per category/ })).not.toBeInTheDocument();
    expect(screen.queryByText(/latest full run/)).not.toBeInTheDocument();
  });
});

describe("Theme", () => {
  it("toggles between dark and light in the dashboard and remembers the choice", async () => {
    document.documentElement.dataset.theme = "dark";
    localStorage.removeItem("catalogpulse-theme");
    mockApi({ "/api/runs": page([]), "/api/overview": emptyOverview() });
    renderAt("/app");
    await userEvent.click(screen.getAllByRole("button", { name: "Switch to light theme" })[0]!);
    expect(document.documentElement.dataset.theme).toBe("light");
    expect(localStorage.getItem("catalogpulse-theme")).toBe("light");
    await userEvent.click(screen.getAllByRole("button", { name: "Switch to dark theme" })[0]!);
    expect(document.documentElement.dataset.theme).toBe("dark");
  });
});

describe("Routing", () => {
  it("redirects old dashboard URLs to /app, keeping the query", async () => {
    mockApi({ "/api/runs": page([]), "/api/products/categories": [], "/api/products": page([]) });
    renderAt("/products?availability=out_of_stock");
    expect(await screen.findByRole("heading", { name: "Product explorer" })).toBeInTheDocument();
    expect(await screen.findByText("No products match these filters")).toBeInTheDocument();
  });

  it("links the dashboard back to the product site", async () => {
    mockApi({ "/api/runs": page([]), "/api/overview": emptyOverview() });
    renderAt("/app");
    expect(await screen.findByText("No extraction has run yet")).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: "Product site" })[0]).toHaveAttribute("href", "/");
    expect(screen.getAllByRole("link", { name: "Overview" })[0]).toHaveAttribute("href", "/app");
  });
});
