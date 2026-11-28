/** The mark: a catalogue row (the baseline) with a single observation pulse. */
export function BrandMark({ className = "size-7" }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={className} aria-hidden>
      <rect width="32" height="32" rx="7" fill="var(--color-raised)" />
      <path d="M5 17h6l3-8 4 15 3-7h6" fill="none" stroke="var(--color-ink)" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}

export function Wordmark({ className = "" }: { className?: string }) {
  return (
    <span className={`inline-flex items-center gap-2.5 ${className}`}>
      <BrandMark />
      <span className="text-[17px] font-semibold tracking-[-0.02em]">CatalogPulse</span>
    </span>
  );
}

export const REPO_URL = "https://github.com/salahadin-hassen/CatalogPulse";
