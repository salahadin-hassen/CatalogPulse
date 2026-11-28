# CatalogPulse: 90-second demo

For recording a screen capture. The dashboard should already have data from earlier runs
(at least one full run). Start it with `catalogpulse serve` and open http://127.0.0.1:8100,
the product page; **Open dashboard** goes to `/app`.

Use a **sample** run on camera: a full run takes about 5 minutes. Timings are cumulative.

---

**0:00–0:10 · Overview**
From the product page, click **Open dashboard**.
> "CatalogPulse extracts a product catalogue, validates every record and keeps a history
> of each product. Everything on this screen comes from the database: a thousand products,
> every observation, and every run."

**0:10–0:30 · Start an extraction**
Open **Data sources**. Point at the allowed host and the request spacing.
Set Scope to **Sample: first 5 listing pages** and click **Start extraction**.
> "Sources are allowlisted in code; there's no box to paste a URL. The crawler checks
> robots.txt, spaces its requests and identifies itself."

**0:30–0:45 · Live progress**
The app opens the new run. Let the progress bar and counters move.
> "Pages fetched, records validated and records stored update while it runs. If a
> request fails or a record is rejected, it shows up in the event log with the reason.
> Nothing is dropped silently."

When it finishes, point at **Succeeded**, the 100% validation and the stored counts.

**0:45–1:05 · Explore products**
Open **Product explorer**. Choose **Poetry** in the category list, click the **Price**
column twice to sort high to low, then open a product.
> "Search, filter and sort work over the stored catalogue. Each product keeps one
> observation per run, so you can see exactly when its price or stock changed."

**1:05–1:20 · Historical changes**
Open **Price monitoring**.
> "Changes are computed between consecutive observations: old price, new price,
> difference, and stock status. The demo site never changes, so these two come from
> a documented test where I edited stored values and the next real run corrected them."

**1:20–1:30 · Export**
Click **CSV** (or **JSON**) and open the downloaded file.
> "Every view exports exactly what's on screen, as CSV or JSON, with spreadsheet-formula
> injection neutralised."

---

Optional extra for a technical audience (about 20 s): run
`catalogpulse quotes --max-pages 2` in a terminal to show the Playwright connector
extracting a JavaScript-rendered site into JSON and CSV.
