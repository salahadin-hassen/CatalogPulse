import { Moon, Sun } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

export type Theme = "light" | "dark";
const KEY = "catalogpulse-theme";

/** The theme already applied to <html> (by the inline script in index.html). */
function current(): Theme {
  return document.documentElement.dataset.theme === "light" ? "light" : "dark";
}

export function applyTheme(theme: Theme) {
  document.documentElement.dataset.theme = theme;
}

/**
 * Follows the system preference until the person picks a theme; their choice is
 * remembered. Every useTheme() instance stays in sync via a DOM event.
 */
export function useTheme() {
  const [theme, setTheme] = useState<Theme>(current);

  useEffect(() => {
    const sync = () => setTheme(current());
    window.addEventListener("catalogpulse-theme", sync);
    const media = window.matchMedia?.("(prefers-color-scheme: light)");
    const onSystem = (e: MediaQueryListEvent) => {
      if (localStorage.getItem(KEY)) return; // an explicit choice wins
      applyTheme(e.matches ? "light" : "dark");
      sync();
    };
    media?.addEventListener?.("change", onSystem);
    return () => {
      window.removeEventListener("catalogpulse-theme", sync);
      media?.removeEventListener?.("change", onSystem);
    };
  }, []);

  const toggle = useCallback(() => {
    const next: Theme = current() === "light" ? "dark" : "light";
    applyTheme(next);
    try {
      localStorage.setItem(KEY, next);
    } catch {
      /* storage unavailable: the choice lasts for this page only */
    }
    window.dispatchEvent(new Event("catalogpulse-theme"));
  }, []);

  return { theme, toggle };
}

export function ThemeToggle({ className = "" }: { className?: string }) {
  const { theme, toggle } = useTheme();
  const next = theme === "light" ? "dark" : "light";
  return (
    <button type="button" onClick={toggle} className={`btn-quiet h-9 px-2.5 ${className}`} aria-label={`Switch to ${next} theme`} title={`Switch to ${next} theme`}>
      {theme === "light" ? <Moon aria-hidden className="size-4" /> : <Sun aria-hidden className="size-4" />}
    </button>
  );
}
