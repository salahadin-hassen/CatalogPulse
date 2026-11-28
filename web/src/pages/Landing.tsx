import { Menu, X } from "lucide-react";
import { type ReactNode, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, type CountBy, type Overview, type RunDetail } from "../api";
import { REPO_URL } from "../components/Brand";
import { dateTime, duration, int, pct } from "../format";
import { useResource } from "../hooks";

/* ------------------------------------------------------------------ data */

const TESTS = 136 + 23;

/** Live figures: overview, latest full run, and the catalogue's categories. */
function useInstance() {
  return useResource(async () => {
    const [overview, runs, categories] = await Promise.all([api.overview(), api.runs({ status: "succeeded", page_size: 20 }), api.categories()]);
    const full = runs.items.find((r) => !r.sample);
    const run = full ? await api.run(full.id) : null;
    return { overview, run, categories };
  }, []);
}

type Instance = ReturnType<typeof useInstance>;

const NAV = [
  { id: "product", label: "Product" },
  { id: "how", label: "How it works" },
  { id: "engineering", label: "Engineering" },
  { id: "try", label: "Try it" },
];

const WRAP = "mx-auto w-full max-w-[1180px] px-6 sm:px-10";

/* ------------------------------------------------------------------ page */

export function LandingPage() {
  const instance = useInstance();
  useEffect(() => {
    document.title = "CatalogPulse: web data extraction and monitoring";
    return () => {
      document.title = "CatalogPulse";
    };
  }, []);

  return (
    <div className="ansel min-h-screen overflow-x-clip text-[18px] leading-relaxed">
      <a href="#top" className="sr-only focus:not-sr-only focus:absolute focus:left-3 focus:top-3 focus:z-50 focus:bg-coral focus:px-3 focus:py-2 focus:text-white">
        Skip to content
      </a>
      <Header />
      <main id="top">
        <Hero instance={instance} />
        <WhatItDoes />
        <ProductView />
        <HowItWorks run={instance.data?.run ?? null} />
        <Engineering />
        <Practice />
        <TryIt run={instance.data?.run ?? null} />
        <Closing />
      </main>
      <Footer />
    </div>
  );
}

/* ------------------------------------------------------------------ header */

function Mark() {
  // The CatalogPulse mark, drawn in the reference's thin-line manner.
  return (
    <svg viewBox="0 0 32 32" className="size-8" aria-hidden>
      <path d="M4 18h6l3.2-9 4.6 15 3.2-8H28" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="square" />
    </svg>
  );
}

/** Which section is in view, for the navigation's current marker. */
function useActiveSection(ids: string[]) {
  const [active, setActive] = useState<string | null>(null);
  useEffect(() => {
    if (!("IntersectionObserver" in window)) return;
    const seen = new Map<string, boolean>();
    const io = new IntersectionObserver(
      (entries) => {
        for (const e of entries) seen.set(e.target.id, e.isIntersecting);
        setActive(ids.find((id) => seen.get(id)) ?? null);
      },
      { rootMargin: "-35% 0px -60% 0px" },
    );
    for (const id of ids) {
      const el = document.getElementById(id);
      if (el) io.observe(el);
    }
    return () => io.disconnect();
  }, [ids]);
  return active;
}

const NAV_IDS = NAV.map((n) => n.id);

function Header() {
  const [open, setOpen] = useState(false);
  const [scrolled, setScrolled] = useState(false);
  const active = useActiveSection(NAV_IDS);
  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 24);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  return (
    <header role="banner" className={`sticky top-0 z-30 bg-night transition-shadow duration-300 ${scrolled ? "shadow-[0_1px_0_var(--color-rule)]" : ""}`}>
      <div className={`flex items-stretch justify-between transition-[height] duration-300 ${scrolled ? "h-16" : "h-20"}`}>
        <Link to="/" className="flex items-center gap-3 px-6 sm:px-10" aria-label="CatalogPulse home">
          <Mark />
          <span className="text-[17px] font-semibold tracking-[-0.02em]">CatalogPulse</span>
        </Link>
        <nav aria-label="Site" className="hidden items-center md:flex">
          <ul className="flex gap-9">
            {NAV.map((n) => (
              <li key={n.id}>
                <a
                  href={`#${n.id}`}
                  aria-current={active === n.id ? "location" : undefined}
                  className={`font-medium relative py-2 text-[15px] transition-colors after:absolute after:inset-x-0 after:-bottom-0.5 after:h-px after:origin-left after:bg-current after:transition-transform after:duration-300 ${
                    active === n.id ? "text-ink after:scale-x-100" : "text-muted after:scale-x-0 hover:text-ink hover:after:scale-x-100"
                  }`}
                >
                  {n.label}
                </a>
              </li>
            ))}
          </ul>
        </nav>
        <div className="flex">
          <button
            className="px-5 text-muted hover:text-ink md:hidden"
            onClick={() => setOpen((o) => !o)}
            aria-expanded={open}
            aria-controls="site-menu"
            aria-label={open ? "Close menu" : "Open menu"}
          >
            {open ? <X aria-hidden className="size-5" /> : <Menu aria-hidden className="size-5" />}
          </button>
          <Link to="/app" className="mr-4 flex items-center self-center whitespace-nowrap rounded-lg bg-coral px-4 py-2.5 text-[14.5px] font-semibold text-white transition-colors hover:bg-coral-deep sm:mr-8 sm:px-5">
            <span className="sm:hidden">Dashboard</span>
            <span className="hidden sm:inline">Open dashboard</span>
          </Link>
        </div>
      </div>
      {open && (
        <nav id="site-menu" aria-label="Site" className="border-y border-rule md:hidden">
          <ul className="px-6 py-2">
            {NAV.map((n) => (
              <li key={n.id}>
                <a href={`#${n.id}`} onClick={() => setOpen(false)} className="font-medium block py-3 text-[16px] text-muted hover:text-ink">
                  {n.label}
                </a>
              </li>
            ))}
            <li>
              <a href={REPO_URL} target="_blank" rel="noreferrer" className="font-medium block py-3 text-[16px] text-muted hover:text-ink">
                Source code
              </a>
            </li>
          </ul>
        </nav>
      )}
    </header>
  );
}

/* ------------------------------------------------------------------ hero */

function Hero({ instance }: { instance: Instance }) {
  const { data, loading } = instance;
  return (
    <section aria-labelledby="hero-title" className="relative">
      <div className={`${WRAP} grid items-end gap-x-12 pt-12 md:grid-cols-12 md:pt-20`}>
        <div className="pb-14 md:col-span-6 md:pb-28 lg:col-span-6">
          <h1 id="hero-title" className="rise text-balance text-[clamp(3.1rem,1.6rem+5vw,6rem)] font-semibold leading-[0.95] tracking-[-0.045em]">
            Structured intelligence.
          </h1>
          <p className="rise mt-6 text-[clamp(1.1rem,1rem+0.4vw,1.35rem)] font-medium tracking-[-0.01em] text-faint" style={{ animationDelay: "60ms" }}>
            Collect. Validate. Monitor. Deliver.
          </p>
          <p className="rise mt-7 max-w-[40ch] text-pretty text-[18px] leading-[1.6] text-muted" style={{ animationDelay: "120ms" }}>
            CatalogPulse turns web pages into structured, validated records, keeps every observation over time, and reports exactly what each run collected and what it
            missed.
          </p>
          <div className="rise mt-10 flex flex-wrap items-center gap-x-7 gap-y-5" style={{ animationDelay: "180ms" }}>
            <Link to="/app" className="rounded-lg bg-coral px-6 py-3.5 text-[15px] font-semibold text-white transition-colors hover:bg-coral-deep">
              Open the dashboard
            </Link>
            <a href="#how" className="group inline-flex items-center gap-1.5 text-[15px] font-medium text-muted transition-colors hover:text-ink">
              See how it works
              <span aria-hidden className="transition-transform group-hover:translate-y-0.5">↓</span>
            </a>
          </div>
        </div>
        <div className="md:col-span-6 lg:col-span-6">
          <CatalogueForm categories={data?.categories} loading={loading} />
        </div>
      </div>
      <Strip overview={data?.overview} run={data?.run ?? null} loading={loading} />
    </section>
  );
}

const ROW = 10.4; // vertical step per category line, in SVG units
const FORM_W = 560;

/**
 * The hero image: the catalogue itself. Each line is one of its categories,
 * as wide as the number of books in it, stacked smallest to largest. Hover a
 * line to read it; click to open that category in the product explorer.
 * Screen readers get the same data as a table.
 */
function CatalogueForm({ categories, loading }: { categories?: CountBy[]; loading: boolean }) {
  const navigate = useNavigate();
  const [hover, setHover] = useState<number | null>(null);
  // Touch has no hover: the first tap reads a line, a second tap on it opens it.
  const [touch, setTouch] = useState(false);
  if (!categories || categories.length === 0) {
    // Reserve the space so nothing jumps when the data arrives.
    return (
      <div className="mx-auto flex aspect-[560/600] max-w-[560px] items-end justify-center md:ml-auto md:mr-0" aria-hidden={loading}>
        {!loading && <p className="pb-10 text-center text-[15px] text-faint">The catalogue appears here once this instance has extracted it.</p>}
      </div>
    );
  }
  const sorted = [...categories].sort((a, b) => a.count - b.count);
  const max = sorted[sorted.length - 1]!.count;
  const H = sorted.length * ROW;
  const biggest = sorted[sorted.length - 1]!;
  const focus = hover !== null ? sorted[hover]! : null;

  return (
    <figure className="relative mx-auto max-w-[560px] md:ml-auto md:mr-0">
      <figcaption className="mb-6 min-h-[4.2rem] text-[14px] leading-snug md:ml-auto md:max-w-[28ch] md:text-right" aria-live="polite">
        {focus ? (
          <>
            <span className="font-semibold tracking-[-0.02em] block text-[1.35rem] text-ink">{focus.key}</span>
            <span className="text-muted">
              {focus.count} {focus.count === 1 ? "book" : "books"}. {touch ? "Tap again" : "Click"} to open in the product explorer.
            </span>
          </>
        ) : (
          <span className="text-pretty text-faint">
            The live catalogue: {sorted.length} categories, each as wide as its number of books, from {sorted[0]!.count} to {biggest.count} ({biggest.key}).{" "}
            {touch ? "Tap" : "Hover or tap"} a line to read it.
          </span>
        )}
      </figcaption>
      <svg viewBox={`0 0 ${FORM_W} ${H}`} className="block h-auto w-full cursor-pointer" aria-hidden onMouseLeave={() => setHover(null)}>
        {sorted.map((c, i) => {
          const w = Math.max(6, (c.count / max) * FORM_W);
          const y = i * ROW + ROW / 2;
          const isFocus = hover === i;
          const dim = hover !== null && !isFocus;
          return (
            <g
              key={c.key}
              onPointerEnter={(e) => e.pointerType === "mouse" && setHover(i)}
              onPointerDown={(e) => setTouch(e.pointerType !== "mouse")}
              onClick={() => {
                if (touch && hover !== i) {
                  setHover(i);
                  return;
                }
                navigate(`/app/products?category=${encodeURIComponent(c.key)}`);
              }}
            >
              {/* a full-width hit area, so thin lines are easy to point at */}
              <rect x={0} y={i * ROW} width={FORM_W} height={ROW} fill="transparent" />
              <line
                x1={(FORM_W - w) / 2}
                x2={(FORM_W + w) / 2}
                y1={y}
                y2={y}
                stroke={isFocus ? "var(--color-coral)" : "var(--color-ink)"}
                strokeOpacity={dim ? 0.18 : isFocus ? 1 : 0.35 + 0.65 * (i / sorted.length)}
                strokeWidth={ROW * (isFocus ? 0.6 : 0.42)}
                style={{ transition: "stroke-opacity 150ms, stroke-width 150ms" }}
              />
            </g>
          );
        })}
      </svg>
      <table className="sr-only">
        <caption>Books per category in the live catalogue, smallest first</caption>
        <thead>
          <tr>
            <th scope="col">Category</th>
            <th scope="col">Books</th>
          </tr>
        </thead>
        <tbody>
          {sorted.map((c) => (
            <tr key={c.key}>
              <th scope="row">{c.key}</th>
              <td>{c.count}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </figure>
  );
}

/** Key facts under the hero. Each links to where the figure comes from. */
function Strip({ overview, run, loading }: { overview?: Overview; run: RunDetail | null; loading: boolean }) {
  const none = (text: string) => (loading ? "…" : text);
  const items: { k: string; v: ReactNode; to?: string }[] = [
    { k: "Products", v: overview ? `${int(overview.products_total)} tracked` : none("Not yet extracted"), to: "/app/products" },
    { k: "Observations", v: overview ? int(overview.snapshots_total) : none("None yet"), to: "/app/changes" },
    {
      k: "Latest full run",
      v: run ? `${run.status === "succeeded" ? "Succeeded" : run.status}, ${duration(run.duration_ms)}` : none("None yet"),
      to: run ? `/app/runs/${run.id}` : undefined,
    },
    { k: "Validation", v: run ? `${pct(run.validation_success_rate)} of records` : none("Not yet measured"), to: "/app/quality" },
    { k: "Tests", v: `${int(TESTS)} automated`, to: undefined },
  ];
  return (
    <div className="mx-auto max-w-[1180px] sm:px-10">
      <div className="taupe px-6 pb-6 pt-5 sm:px-10">
        <p className="font-medium text-[12px] text-faint">Live from this instance</p>
        <dl className="mt-3 grid grid-cols-2 gap-x-8 gap-y-5 md:grid-cols-5" aria-busy={loading}>
          {items.map(({ k, v, to }) => (
            <div key={k}>
              <dt className="font-medium text-[13px] font-semibold">{k}</dt>
              <dd className="mt-1 text-[16px] text-muted">
                {to && !loading ? (
                  <Link to={to} className="underline decoration-transparent underline-offset-4 transition-colors hover:text-ink hover:decoration-current">
                    {v}
                  </Link>
                ) : (
                  v
                )}
              </dd>
            </div>
          ))}
        </dl>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------ sections */

function Section({ id, label, title, children }: { id: string; label: string; title: string; children: ReactNode }) {
  return (
    <section id={id} aria-labelledby={`${id}-title`} className="scroll-mt-16">
      <div className={`${WRAP} py-24 md:py-32`}>
        <div className="grid gap-10 md:grid-cols-12">
          <div className="md:col-span-4">
            <h2 id={`${id}-title`} className="text-balance text-[clamp(2.1rem,1.6rem+1.6vw,2.9rem)] font-semibold leading-[1.05] tracking-[-0.035em]">
              {title}
            </h2>
            <span className="sr-only">{label}</span>
          </div>
          <div className="md:col-span-8">{children}</div>
        </div>
      </div>
    </section>
  );
}

function WhatItDoes() {
  const items: [string, string][] = [
    ["Collect", "Follows a catalogue's pagination to the last page and extracts every product from allowlisted sources. JavaScript-rendered pages go through a separate Playwright connector."],
    ["Validate", "Prices, currencies, stock and ratings are normalised and every record is checked before it is stored. Rejections keep their reasons; duplicates are removed."],
    ["Monitor", "Each product is stored once in PostgreSQL and observed on every run, so price and availability changes show up with their previous values."],
    ["Deliver", "A dashboard for runs, products, changes and data quality, with CSV and JSON exports and a REST API."],
  ];
  return (
    <Section id="product" label="What it does" title="Four verbs, done properly">
      <dl className="grid gap-x-12 gap-y-10 sm:grid-cols-2">
        {items.map(([t, d]) => (
          <div key={t} className="border-t border-rule pt-5">
            <dt className="font-semibold tracking-[-0.02em] text-[1.6rem]">{t}</dt>
            <dd className="mt-2 text-pretty text-[17px] leading-[1.65] text-muted">{d}</dd>
          </div>
        ))}
      </dl>
    </Section>
  );
}

function ProductView() {
  return (
    <section aria-label="The dashboard" className="border-y border-rule">
      <div className={`${WRAP} py-20 md:py-28`}>
        <img src="/product/light/overview.png" width={1440} height={900} alt="The CatalogPulse dashboard: products tracked, run timeline, recent runs and latest changes" className="block h-auto w-full" />
        <p className="mt-5 text-center text-[15px] text-faint">
          The dashboard, running on its own data.{" "}
          <Link to="/app" className="text-muted underline decoration-rule-strong underline-offset-4 hover:text-ink">
            Open it
          </Link>
        </p>
      </div>
    </section>
  );
}

function HowItWorks({ run }: { run: RunDetail | null }) {
  const steps: [string, string, string | null][] = [
    ["Source", "robots.txt checked; one allowlisted host", run?.expected_records ? `${int(run.expected_records)} announced` : null],
    ["Extract", "Pagination followed, pages fetched politely", run ? `${int(run.pages_fetched)} pages` : null],
    ["Validate", "Normalised, validated, de-duplicated", run ? `${pct(run.validation_success_rate)} valid` : null],
    ["Store", "Updated in place, one observation per run", run ? `${int(run.snapshots_created)} observations` : null],
    ["Monitor", "Changes recorded, the run given its status", run ? `${int(run.price_changes + run.availability_changes)} changes` : null],
    ["Export", "CSV and JSON, as filtered on screen", null],
  ];
  return (
    <Section id="how" label="How it works" title="Six stages, each accountable">
      <ol className="border-t border-rule">
        {steps.map(([name, text, fig], i) => (
          <li key={name} className="grid grid-cols-[2.5rem_1fr] items-baseline gap-x-4 border-b border-rule py-5 sm:grid-cols-[2.5rem_9rem_1fr_auto]">
            <span className="text-[15px] tabular-nums text-faint">{String(i + 1).padStart(2, "0")}</span>
            <span className="font-semibold tracking-[-0.02em] text-[1.35rem]">{name}</span>
            <span className="col-start-2 text-[16px] text-muted sm:col-start-auto">{text}</span>
            {fig && <span className="col-start-2 text-[16px] tabular-nums sm:col-start-auto sm:text-right">{fig}</span>}
          </li>
        ))}
      </ol>
      {run && (
        <p className="mt-5 text-[15px] text-faint">
          Figures from this instance's latest full run: #{run.id}, {dateTime(run.started_at)}, {duration(run.duration_ms)}.
        </p>
      )}
    </Section>
  );
}

function Engineering() {
  const rules: [string, string][] = [
    ["Bounded retries", "15-second timeouts; up to 3 retries with backoff and jitter; Retry-After honoured up to 60 seconds."],
    ["Polite by default", "At most 4 requests in flight, 250 ms apart per host; the browser connector, one page a second."],
    ["Restricted hosts", "Only allowlisted hosts on default ports; every redirect hop checked."],
    ["Provenance", "Every record keeps its source URL and extraction time; every observation, its run."],
    ["No silent failures", "Network, HTTP, parsing, validation and storage failures are counted and logged separately."],
    ["Tested offline", `${int(TESTS)} automated tests against saved pages and local fixtures, never a live site.`],
  ];
  return (
    <Section id="engineering" label="Engineering" title="Built to be relied on">
      <dl className="grid gap-x-12 sm:grid-cols-2">
        {rules.map(([t, d]) => (
          <div key={t} className="border-t border-rule py-5">
            <dt className="font-medium text-[15px] font-semibold">{t}</dt>
            <dd className="mt-1.5 text-pretty text-[17px] leading-[1.6] text-muted">{d}</dd>
          </div>
        ))}
      </dl>
      <p className="mt-6 text-[16px] text-muted">
        One API process, no scheduler yet: runs start from the dashboard or the command line.{" "}
        <a href={REPO_URL} target="_blank" rel="noreferrer" className="underline decoration-rule-strong underline-offset-4 hover:text-ink">
          Read the code
        </a>
      </p>
    </Section>
  );
}

function Practice() {
  return (
    <Section id="practice" label="Practice data" title="Demonstrated in the open">
      <p className="max-w-[56ch] text-pretty text-[17px] leading-[1.65] text-muted">
        CatalogPulse runs against two public sandboxes published by Zyte for scraping practice. They are not customer deployments, and their prices and ratings are
        made up.
      </p>
      <dl className="mt-10 grid gap-x-12 gap-y-8 sm:grid-cols-2">
        <div className="border-t border-rule pt-5">
          <dt className="font-semibold tracking-[-0.02em] text-[1.6rem]">Books to Scrape</dt>
          <dd className="mt-2 text-[17px] leading-[1.6] text-muted">A catalogue of 1,000 books over 50 pages, extracted into PostgreSQL and tracked across runs.</dd>
          <dd className="mt-3">
            <a href="https://books.toscrape.com/" target="_blank" rel="noreferrer" className="font-medium text-[14px] text-faint hover:text-ink">
              books.toscrape.com
            </a>
          </dd>
        </div>
        <div className="border-t border-rule pt-5">
          <dt className="font-semibold tracking-[-0.02em] text-[1.6rem]">Quotes to Scrape</dt>
          <dd className="mt-2 text-[17px] leading-[1.6] text-muted">Ten JavaScript-rendered pages, read in headless Chromium and exported as JSON and CSV.</dd>
          <dd className="mt-3">
            <a href="https://quotes.toscrape.com/js/" target="_blank" rel="noreferrer" className="font-medium text-[14px] text-faint hover:text-ink">
              quotes.toscrape.com/js
            </a>
          </dd>
        </div>
      </dl>
    </Section>
  );
}

/** A three-step path into the product for a first-time visitor. */
function TryIt({ run }: { run: RunDetail | null }) {
  const steps: { title: string; text: string; to: string; action: string }[] = [
    { title: "Open the dashboard", text: "See the catalogue, every run and what changed, read from the database.", to: "/app", action: "Open the dashboard" },
    {
      title: "Start a sample run",
      text: "In Data sources, choose a one-page sample and start it. It finishes in about ten seconds; a full run takes about five minutes.",
      to: "/app/sources",
      action: "Go to data sources",
    },
    {
      title: "Follow the data",
      text: run ? `Open the run to see every page and record, then browse the ${int(run.records_valid)} products it validated.` : "Open the run to see every page and record, then browse the products.",
      to: "/app/products",
      action: "Browse the products",
    },
  ];
  return (
    <Section id="try" label="Try it" title="In under a minute">
      <ol className="grid gap-x-10 gap-y-10 sm:grid-cols-3">
        {steps.map((s, i) => (
          <li key={s.title} className="flex flex-col border-t border-rule pt-5">
            <span className="text-[15px] tabular-nums text-faint">{String(i + 1).padStart(2, "0")}</span>
            <h3 className="font-semibold tracking-[-0.02em] mt-2 text-[1.5rem] leading-tight">{s.title}</h3>
            <p className="mt-2 flex-1 text-pretty text-[16.5px] leading-[1.6] text-muted">{s.text}</p>
            <Link to={s.to} className="font-medium mt-5 self-start border-b border-rule-strong pb-1 text-[14px] transition-colors hover:border-ink">
              {s.action}
            </Link>
          </li>
        ))}
      </ol>
    </Section>
  );
}

function Closing() {
  return (
    <section aria-labelledby="closing-title" className="border-t border-rule">
      <div className={`${WRAP} py-24 text-center md:py-32`}>
        <h2 id="closing-title" className="text-balance text-[clamp(2.6rem,1.6rem+3vw,4.4rem)] font-semibold leading-[1.0] tracking-[-0.04em]">
          Reliable data, run after run.
        </h2>
        <div className="mt-10 flex flex-wrap items-center justify-center gap-x-10 gap-y-5">
          <Link to="/app" className="rounded-lg bg-coral px-7 py-3.5 text-[15px] font-semibold text-white transition-colors hover:bg-coral-deep">
            Open the dashboard
          </Link>
          <a href={REPO_URL} target="_blank" rel="noreferrer" className="font-medium border-b border-rule-strong pb-1 text-[15px] text-muted transition-colors hover:border-ink hover:text-ink">
            Read the source code
          </a>
        </div>
      </div>
    </section>
  );
}

function Footer() {
  return (
    <footer className="mx-auto max-w-[1180px] sm:px-10">
      <div className="taupe grid grid-cols-2 gap-x-8 gap-y-5 px-6 py-6 sm:px-10 md:grid-cols-4">
        <div>
          <p className="font-medium text-[13px] font-semibold">Dashboard</p>
          <Link to="/app" className="mt-1 block text-[16px] text-muted hover:text-ink">
            Open the app
          </Link>
        </div>
        <div>
          <p className="font-medium text-[13px] font-semibold">API</p>
          <a href="/docs" className="mt-1 block text-[16px] text-muted hover:text-ink">
            Reference
          </a>
        </div>
        <div>
          <p className="font-medium text-[13px] font-semibold">Source</p>
          <a href={REPO_URL} target="_blank" rel="noreferrer" className="mt-1 block text-[16px] text-muted hover:text-ink">
            GitHub
          </a>
        </div>
        <div>
          <p className="font-medium text-[13px] font-semibold">Data</p>
          <p className="mt-1 text-[16px] text-muted">Practice sites only</p>
        </div>
      </div>
      <p className="px-6 py-8 text-center text-[14px] text-faint sm:px-0">A portfolio project. Collect. Validate. Monitor. Deliver.</p>
    </footer>
  );
}
