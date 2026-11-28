import { expect, test } from "@playwright/test";

// Drives the real dashboard against the real API + database:
// start a sample extraction from the UI, watch it complete, then check that
// what the screens show matches what the API (i.e. the database) returns.
test("dashboard: trigger extraction, monitor it, verify data, export", async ({ page, request }) => {
  // Public landing page -> dashboard
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1, name: "Structured intelligence." })).toBeVisible();
  await page.getByRole("banner").getByRole("link", { name: /Open dashboard/ }).click();
  await expect(page).toHaveURL(/\/app$/);
  await expect(page.getByRole("heading", { level: 1, name: "Overview" })).toBeVisible();
  await page.getByRole("navigation", { name: "Dashboard" }).getByRole("link", { name: "Data sources" }).click();
  await expect(page).toHaveURL(/\/app\/sources$/);
  await page.getByLabel("Scope").selectOption("1");
  await page.getByRole("button", { name: /Start extraction/ }).click();

  await expect(page).toHaveURL(/\/app\/runs\/\d+$/);
  const runId = Number(page.url().split("/").pop());
  await expect(page.getByRole("heading", { name: `Run #${runId}` })).toBeVisible();

  // Completed status appears without a reload (the page polls while running).
  const header = page.locator("main header");
  await expect(header.getByText(/^(Succeeded|Partial|Failed)$/)).toBeVisible({ timeout: 150_000 });

  const run = await (await request.get(`/api/runs/${runId}`)).json();
  expect(run.status).toBe("succeeded");
  expect(run.sample).toBe(true);
  await expect(header.getByText("Succeeded")).toBeVisible();
  const crawl = page.locator("section", { has: page.getByRole("heading", { name: "Crawl" }) });
  await expect(crawl.getByText(`${run.pages_fetched}/${run.pages_discovered}`)).toBeVisible();
  const records = page.locator("section", { has: page.getByRole("heading", { name: "Records" }) });
  await expect(records.getByText(String(run.records_valid), { exact: true }).first()).toBeVisible();

  // Runs list shows the new run first.
  await page.goto("/app/runs");
  await expect(page.getByRole("link", { name: `#${runId}` })).toBeVisible();

  // Product explorer total equals the API's count for the same filter.
  const api = await (await request.get("/api/products?category=Poetry&page_size=1")).json();
  await page.goto("/app/products?category=Poetry");
  await expect(page.getByText(new RegExp(`of ${api.total} products`))).toBeVisible();

  // Changes page shows the same number of changes as the API.
  const changes = await (await request.get("/api/changes?page_size=1")).json();
  await page.goto("/app/changes");
  await expect(page.getByText(`${changes.total} changes`, { exact: true })).toBeVisible();

  // CSV download from the explorer contains exactly the filtered rows.
  await page.goto("/app/products?category=Poetry");
  const [download] = await Promise.all([page.waitForEvent("download"), page.getByRole("link", { name: /CSV/ }).click()]);
  const path = await download.path();
  const fs = await import("node:fs");
  const lines = fs.readFileSync(path, "utf8").trim().split(/\r?\n/);
  expect(lines[0]).toContain("external_id");
  expect(lines.length - 1).toBe(api.total);

  await page.goto("/app");
  await expect(page.getByRole("link", { name: new RegExp(`Run ${runId}, succeeded`) })).toBeVisible();
  // Old URLs still work
  await page.goto(`/runs/${runId}`);
  await expect(page).toHaveURL(new RegExp(`/app/runs/${runId}$`));
});
