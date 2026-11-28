import { defineConfig } from "@playwright/test";

// Manual end-to-end check against a running CatalogPulse (API + built dashboard).
// Not part of CI: it triggers a real (sample) crawl of the practice site.
export default defineConfig({
  testDir: "./e2e",
  timeout: 180_000,
  use: {
    baseURL: process.env.CATALOGPULSE_URL ?? "http://127.0.0.1:8100",
    channel: "chrome",
    viewport: { width: 1440, height: 1000 },
  },
});
