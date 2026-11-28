// Typed client for the CatalogPulse API. Types mirror src/catalogpulse/api/schemas.py.

export type RunStatus = "running" | "succeeded" | "partial" | "failed";

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  pages: number;
}

export interface RunSummary {
  id: number;
  source_slug: string;
  status: RunStatus;
  started_at: string;
  finished_at: string | null;
  duration_ms: number | null;
  expected_records: number | null;
  pages_discovered: number;
  pages_fetched: number;
  records_valid: number;
  records_invalid: number;
  records_inserted: number;
  records_updated: number;
  records_unchanged: number;
  requests_failed: number;
  price_changes: number;
  availability_changes: number;
  sample: boolean;
  error_summary: string | null;
}

export interface RunDetail extends RunSummary {
  source_name: string;
  config_snapshot: Record<string, unknown>;
  requests_made: number;
  retries: number;
  avg_request_ms: number | null;
  parse_failures: number;
  records_extracted: number;
  records_duplicate: number;
  records_failed_persist: number;
  snapshots_created: number;
  extraction_success_rate: number | null;
  validation_success_rate: number | null;
  completeness_rate: number | null;
  progress: number | null;
  elapsed_ms: number;
}

export interface EventOut {
  id: number;
  occurred_at: string;
  event_type: string;
  level: "info" | "warning" | "error";
  url: string | null;
  message: string;
  context: Record<string, unknown>;
}

export interface SourceOut {
  slug: string;
  name: string;
  base_url: string;
  source_type: string;
  status: string;
  allowed_hosts: string[];
  min_interval_s: number;
  concurrency: number;
  terms: string | null;
  registered: boolean;
  product_count: number;
  run_count: number;
  last_run: RunSummary | null;
  active_run_id: number | null;
}

export interface ProductOut {
  id: number;
  source_slug: string;
  external_id: string;
  title: string;
  price: string;
  currency: string;
  availability: "in_stock" | "out_of_stock" | "unknown";
  stock_quantity: number | null;
  rating: number | null;
  category: string | null;
  product_url: string;
  image_url: string | null;
  first_seen_at: string;
  last_seen_at: string;
}

export interface SnapshotOut {
  run_id: number;
  observed_at: string;
  price: string;
  currency: string;
  availability: string;
  stock_quantity: number | null;
  changed_fields: string[];
  previous_price: string | null;
  previous_availability: string | null;
}

export interface ProductDetail extends ProductOut {
  description: string | null;
  source_url: string;
  first_seen_run_id: number | null;
  last_seen_run_id: number | null;
  history: SnapshotOut[];
}

export interface ChangeOut {
  snapshot_id: number;
  run_id: number;
  observed_at: string;
  product_id: number;
  external_id: string;
  title: string;
  category: string | null;
  changed_fields: string[];
  price: string;
  previous_price: string | null;
  price_delta: string | null;
  currency: string;
  availability: string;
  previous_availability: string | null;
}

export interface CountBy {
  key: string;
  count: number;
}

export interface TrendPoint {
  run_id: number;
  started_at: string;
  status: RunStatus;
  duration_ms: number | null;
  records_valid: number;
  records_inserted: number;
  records_updated: number;
  price_changes: number;
  availability_changes: number;
  sample: boolean;
}

export interface Overview {
  products_total: number;
  products_in_stock: number;
  categories_total: number;
  sources_total: number;
  snapshots_total: number;
  avg_price: string | null;
  currency: string | null;
  runs_total: number;
  runs_by_status: CountBy[];
  price_changes_total: number;
  availability_changes_total: number;
  last_run: RunSummary | null;
  last_successful_run: RunSummary | null;
  active_runs: RunSummary[];
  recent_runs: RunSummary[];
  recent_changes: ChangeOut[];
  trend: TrendPoint[];
}

export interface FieldCompleteness {
  field: string;
  present: number;
  total: number;
  rate: number | null;
}

export interface RunQuality {
  run_id: number;
  started_at: string;
  status: RunStatus;
  sample: boolean;
  records_extracted: number;
  records_valid: number;
  records_invalid: number;
  parse_failures: number;
  requests_failed: number;
  expected_records: number | null;
  validation_success_rate: number | null;
  extraction_success_rate: number | null;
  completeness_rate: number | null;
}

export interface Quality {
  products_total: number;
  field_completeness: FieldCompleteness[];
  duplicate_product_urls: number;
  latest_full_run: RunQuality | null;
  runs: RunQuality[];
  rejections_by_type: CountBy[];
  recent_rejections: EventOut[];
}

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

type Params = Record<string, string | number | boolean | null | undefined>;

export function qs(params: Params = {}): string {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") sp.set(k, String(v));
  }
  const s = sp.toString();
  return s ? `?${s}` : "";
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(path, { headers: { Accept: "application/json" }, ...init });
  } catch {
    throw new ApiError(0, "Can't reach the CatalogPulse API. Check that it is running on port 8100.");
  }
  if (!res.ok) {
    let detail = `Request failed with HTTP ${res.status}`;
    try {
      const body = await res.json();
      if (typeof body.detail === "string") detail = body.detail;
      else if (Array.isArray(body.detail) && body.detail[0]?.msg) detail = body.detail[0].msg;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  overview: () => request<Overview>("/api/overview"),
  sources: () => request<SourceOut[]>("/api/sources"),
  startRun: (slug: string, maxPages: number | null) =>
    request<{ run_id: number; status: RunStatus }>(`/api/sources/${encodeURIComponent(slug)}/runs`, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify(maxPages ? { max_pages: maxPages } : {}),
    }),
  runs: (p: Params) => request<Page<RunSummary>>(`/api/runs${qs(p)}`),
  run: (id: number) => request<RunDetail>(`/api/runs/${id}`),
  runEvents: (id: number, p: Params) => request<Page<EventOut>>(`/api/runs/${id}/events${qs(p)}`),
  products: (p: Params) => request<Page<ProductOut>>(`/api/products${qs(p)}`),
  categories: () => request<CountBy[]>("/api/products/categories"),
  product: (id: number) => request<ProductDetail>(`/api/products/${id}`),
  changes: (p: Params) => request<Page<ChangeOut>>(`/api/changes${qs(p)}`),
  quality: () => request<Quality>("/api/quality"),
};

export const exportUrl = (kind: "products" | "changes", fmt: "csv" | "json", p: Params) =>
  `/api/exports/${kind}.${fmt}${qs(p)}`;
