import { Download } from "lucide-react";
import { exportUrl } from "../api";

type Params = Record<string, string | number | undefined>;

/** Real downloads: plain links to the export endpoints with the active filters. */
export function ExportLinks({ kind, params, count }: { kind: "products" | "changes"; params: Params; count?: number }) {
  const disabled = count === 0;
  const cls = `btn-quiet ${disabled ? "pointer-events-none opacity-50" : ""}`;
  const title = count !== undefined ? `Download ${count.toLocaleString("en-GB")} ${kind} matching the current filters` : undefined;
  return (
    <div className="flex items-center gap-2" aria-label={`Export ${kind}`}>
      <a className={cls} href={exportUrl(kind, "csv", params)} download aria-disabled={disabled} title={title}>
        <Download aria-hidden className="size-4" /> CSV
      </a>
      <a className={cls} href={exportUrl(kind, "json", params)} download aria-disabled={disabled} title={title}>
        <Download aria-hidden className="size-4" /> JSON
      </a>
    </div>
  );
}
