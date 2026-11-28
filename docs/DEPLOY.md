# Deploying CatalogPulse to catalogpulse.sahelyon.com

CatalogPulse deploys as one Docker container (API plus the built dashboard) and
one PostgreSQL database, on Render, from this repository's `render.yaml`.
DNS for sahelyon.com is on Cloudflare.

## 1. Create the services on Render

1. In the Render dashboard choose **New > Blueprint** and connect the GitHub
   repository `salahadin-hassen/CatalogPulse`, branch `main`.
2. Render reads `render.yaml` and proposes:
   - a web service **catalogpulse** (Docker, free plan, one instance), and
   - a PostgreSQL database **catalogpulse-db** (free plan).

   Apply it. The first build takes a few minutes (it builds the dashboard and
   the Python image). On start the container runs the database migrations,
   then serves on Render's `$PORT`.
3. When the deploy is live, open the service's `onrender.com` address and check
   `/api/health` returns `{"status":"ok",...}`.

## 2. Point catalogpulse.sahelyon.com at it

`render.yaml` already lists the domain. In the service's **Settings > Custom
Domains**, Render shows the DNS target (usually the service's
`<name>.onrender.com` hostname).

In **Cloudflare > sahelyon.com > DNS**, add:

| Type | Name | Target | Proxy status |
|---|---|---|---|
| CNAME | `catalogpulse` | the `onrender.com` hostname Render shows | DNS only (grey cloud) |

Keep it **DNS only** until Render shows the domain as verified and the
certificate as issued. You can then switch the proxy on if you want; if you do,
set Cloudflare's SSL/TLS mode to **Full (strict)**.

## 3. Load data

A new database is empty, so the product page shows placeholders until the
first run. Open `https://catalogpulse.sahelyon.com/app/sources` and start a
**full catalogue** run (about 5 minutes). Everything on the product page and in
the dashboard fills in from that run.

## What to know about this setup

- **One process.** Extraction runs execute inside the API process, so the
  service must stay at one instance (`numInstances: 1`).
- **Cooldown.** `CATALOGPULSE_RUN_COOLDOWN_S=600` allows one run per source
  every 10 minutes; extra attempts get HTTP 429 with the wait time, which the
  dashboard shows.
- **Free plan limits.** Render's free web services sleep after a period without
  traffic (the first visit then takes about a minute), and free PostgreSQL
  databases expire after a limited period. Use paid plans for anything that must
  stay up.
- **Practice data only.** The deployment crawls the allowlisted practice sites;
  there is no way to submit other URLs.
- The Playwright connector is not installed in the image (it isn't used by the
  web app); run `catalogpulse quotes` locally.
