const SYMBOLS: Record<string, string> = { GBP: "£", USD: "$", EUR: "€", JPY: "¥", INR: "₹" };

export function money(amount: string | number | null | undefined, currency?: string | null): string {
  if (amount === null || amount === undefined || amount === "") return "—";
  const n = typeof amount === "number" ? amount : Number(amount);
  if (!Number.isFinite(n)) return "—";
  const sym = currency ? (SYMBOLS[currency] ?? `${currency} `) : "";
  const sign = n < 0 ? "−" : "";
  return `${sign}${sym}${Math.abs(n).toFixed(2)}`;
}

export function signedMoney(delta: string | null, currency: string): string {
  if (delta === null) return "—";
  const n = Number(delta);
  if (n === 0) return money(0, currency);
  return (n > 0 ? "+" : "") + money(n, currency);
}

export function int(n: number | null | undefined): string {
  return n === null || n === undefined ? "—" : n.toLocaleString("en-GB");
}

export function pct(rate: number | null | undefined, digits = 1): string {
  if (rate === null || rate === undefined) return "—";
  return `${(rate * 100).toFixed(digits)}%`;
}

export function duration(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return "—";
  if (ms < 1000) return `${ms} ms`;
  const s = ms / 1000;
  if (s < 60) return `${s.toFixed(1)} s`;
  const m = Math.floor(s / 60);
  const rest = Math.round(s - m * 60);
  if (m < 60) return `${m} min ${rest.toString().padStart(2, "0")} s`;
  const h = Math.floor(m / 60);
  return `${h} h ${(m % 60).toString().padStart(2, "0")} min`;
}

export function dateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleString("en-GB", {
    day: "2-digit",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function relative(iso: string | null | undefined, now: number = Date.now()): string {
  if (!iso) return "never";
  const diff = Math.round((now - new Date(iso).getTime()) / 1000);
  if (diff < 45) return "just now";
  if (diff < 3600) return `${Math.round(diff / 60)} min ago`;
  if (diff < 86400) return `${Math.round(diff / 3600)} h ago`;
  return `${Math.round(diff / 86400)} d ago`;
}

export const availabilityLabel: Record<string, string> = {
  in_stock: "In stock",
  out_of_stock: "Out of stock",
  unknown: "Unknown",
};

export const fieldLabel: Record<string, string> = {
  external_id: "Product ID (UPC)",
  title: "Title",
  price: "Price",
  currency: "Currency",
  availability: "Availability",
  stock_quantity: "Stock count",
  rating: "Rating",
  category: "Category",
  description: "Description",
  image_url: "Image",
  product_url: "Product URL",
};

export function eventLabel(t: string): string {
  const map: Record<string, string> = {
    fetch_failed_http: "HTTP error",
    fetch_failed_transport: "Network error",
    fetch_failed_disallowed: "Blocked by policy",
    parse_failed: "Page didn't parse",
    normalization_failed: "Field couldn't be normalised",
    validation_failed: "Record failed validation",
    persist_failed: "Couldn't save record",
    duplicate_skipped: "Duplicate skipped",
    run_crashed: "Run crashed",
    run_interrupted: "Run interrupted",
  };
  return map[t] ?? t.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
}
