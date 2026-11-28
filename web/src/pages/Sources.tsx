import { CheckCircle2, ExternalLink, Play, ShieldCheck } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, ApiError, type SourceOut } from "../api";
import { ErrorState, Figure, Loading, PageHeader, Panel, StatusBadge } from "../components/ui";
import { dateTime, int, relative } from "../format";
import { useResource } from "../hooks";

const SCOPES = [
  { value: "", label: "Full catalogue" },
  { value: "1", label: "Sample: first listing page" },
  { value: "5", label: "Sample: first 5 listing pages" },
];

export function SourcesPage() {
  const sources = useResource(api.sources, [], { poll: true, pollMs: 4000 });
  return (
    <>
      <PageHeader
        title="Data sources"
        intro="Only sources defined and reviewed in code can be crawled. There is no way to submit an arbitrary URL."
      />
      {!sources.data ? (
        <Panel>{sources.error ? <ErrorState error={sources.error} onRetry={sources.reload} /> : <Loading />}</Panel>
      ) : (
        <div className="space-y-6">
          {sources.data.map((s) => (
            <SourceCard key={s.slug} source={s} onStarted={sources.reload} />
          ))}
        </div>
      )}
    </>
  );
}

function SourceCard({ source: s, onStarted }: { source: SourceOut; onStarted: () => void }) {
  const [scope, setScope] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const navigate = useNavigate();
  const running = s.active_run_id !== null;

  async function start() {
    setBusy(true);
    setError(undefined);
    try {
      const res = await api.startRun(s.slug, scope ? Number(scope) : null);
      onStarted();
      navigate(`/app/runs/${res.run_id}`, { state: { justStarted: true } });
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "The run could not be started.");
      onStarted();
    } finally {
      setBusy(false);
    }
  }

  return (
    <Panel
      flush
      title={
        <span className="flex items-baseline gap-3">
          {s.name}
          <span className="text-sm font-normal text-faint">{s.source_type === "static_html" ? "Static HTML" : s.source_type}</span>
        </span>
      }
      aside={
        <a href={s.base_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 hover:text-ink">
          {new URL(s.base_url).host} <ExternalLink aria-hidden className="size-3.5" />
        </a>
      }
    >
      <div className="grid lg:grid-cols-[1fr_340px] lg:divide-x lg:divide-rule max-lg:divide-y max-lg:divide-rule">
        <div className="p-5 lg:pr-6">
          <dl className="grid grid-cols-2 gap-6 sm:grid-cols-4">
            <Figure label="Products stored" value={int(s.product_count)} />
            <Figure label="Runs" value={int(s.run_count)} />
            <Figure label="Request spacing" value={`${s.min_interval_s * 1000} ms`} note="Minimum, per host" />
            <Figure label="Parallel requests" value={s.concurrency} note="Maximum" />
          </dl>
          <div className="mt-6 space-y-2 text-sm text-muted">
            <p className="flex items-start gap-2">
              <ShieldCheck aria-hidden className="mt-0.5 size-4 shrink-0 text-accent" />
              <span>
                Allowed hosts: <span className="text-ink">{s.allowed_hosts.join(", ")}</span>. Redirects to any other host are blocked; robots.txt is checked on every run.
              </span>
            </p>
            {s.terms && (
              <p className="flex items-start gap-2">
                <CheckCircle2 aria-hidden className="mt-0.5 size-4 shrink-0 text-accent" />
                <span>{s.terms}</span>
              </p>
            )}
          </div>
          <div className="mt-6 border-t border-rule pt-4 text-sm">
            {s.last_run ? (
              <p className="flex flex-wrap items-center gap-x-3 gap-y-1 text-muted">
                Last run
                <Link to={`/app/runs/${s.last_run.id}`} className="font-medium text-accent hover:underline">
                  #{s.last_run.id}
                </Link>
                <StatusBadge status={s.last_run.status} />
                <span>
                  started {dateTime(s.last_run.started_at)} ({relative(s.last_run.started_at)}), {int(s.last_run.records_valid)} valid records
                </span>
              </p>
            ) : (
              <p className="text-muted">This source has not been run yet.</p>
            )}
          </div>
        </div>

        <div className="p-5 lg:pl-6">
          <h3 className="font-semibold">Start an extraction</h3>
          {running ? (
            <div className="mt-3 space-y-3 text-sm">
              <p className="text-muted">Run #{s.active_run_id} is in progress. A source runs one extraction at a time.</p>
              <Link to={`/app/runs/${s.active_run_id}`} className="btn-quiet">
                Watch run #{s.active_run_id}
              </Link>
            </div>
          ) : (
            <div className="mt-3 space-y-3">
              <label className="block text-sm">
                <span className="text-muted">Scope</span>
                <select className="field mt-1 w-full" value={scope} onChange={(e) => setScope(e.target.value)}>
                  {SCOPES.map((o) => (
                    <option key={o.value} value={o.value}>
                      {o.label}
                    </option>
                  ))}
                </select>
              </label>
              <p className="text-xs leading-relaxed text-faint">
                A full run fetches about 1,050 pages and takes roughly 5 minutes at the configured rate. Samples aren't checked for catalogue completeness.
              </p>
              <button className="btn-primary w-full justify-center" onClick={start} disabled={busy}>
                <Play aria-hidden className="size-4" /> {busy ? "Starting…" : "Start extraction"}
              </button>
              {error && (
                <p role="alert" className="text-sm text-bad">
                  {error}
                </p>
              )}
            </div>
          )}
        </div>
      </div>
    </Panel>
  );
}
