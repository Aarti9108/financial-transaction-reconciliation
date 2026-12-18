import { useState, useEffect, useRef, useSyncExternalStore } from "react";
const THEMES = [
  {
    id: "deep-forest",
    name: "Deep Forest & Sage",
    short: "Deep Forest",
    swatch: "#0F766E",
    sidebar: "#0B2520",
  },
  {
    id: "nordic-minimal",
    name: "Nordic Minimal",
    short: "Nordic Minimal",
    swatch: "#0F172A",
    sidebar: "#F8FAFC",
  },
  {
    id: "obsidian-indigo",
    name: "Obsidian & Indigo",
    short: "Obsidian Dark",
    swatch: "#6366F1",
    sidebar: "#0B0F19",
  },
  {
    id: "warm-stone",
    name: "Warm Stone & Espresso",
    short: "Warm Stone",
    swatch: "#B45309",
    sidebar: "#1C1917",
  },
  {
    id: "midnight-plum",
    name: "Midnight Plum",
    short: "Midnight Plum",
    swatch: "#4F46E5",
    sidebar: "#1E1B2E",
  },
  {
    id: "royal-blue",
    name: "Classic Royal Blue",
    short: "Royal Blue",
    swatch: "#1D4ED8",
    sidebar: "#0A1931",
  },
];
function preferredTheme() {
  try {
    return THEMES.find((t) => t.id === localStorage.getItem("ledgerly.theme"));
  } catch {
    return undefined;
  }
}
let current = preferredTheme() ?? THEMES[0];
document.documentElement.dataset.theme = current.id;
function listen(fn: () => void) {
  window.addEventListener("theme", fn);
  return () => window.removeEventListener("theme", fn);
}
export function useTheme() {
  return useSyncExternalStore(listen, () => current);
}
export function ThemeMenu({ compact = false }) {
  const theme = useTheme();
  const ref = useRef<HTMLDivElement>(null);
  const [open, set] = useState(false);
  useEffect(() => {
    function close(e: Event) {
      if (!ref.current?.contains(e.target as Node)) set(false);
    }
    document.addEventListener("pointerdown", close);
    return () => document.removeEventListener("pointerdown", close);
  }, []);
  const choices = THEMES.map((t) => (
    <button
      key={t.id}
      title={t.name}
      aria-label={t.name}
      aria-pressed={theme === t}
      onClick={() => {
        current = t;
        document.documentElement.dataset.theme = t.id;
        set(false);
        window.dispatchEvent(new Event("theme"));
        try {
          localStorage.setItem("ledgerly.theme", t.id);
        } catch {
          /* Storage can be disabled in private windows. */
        }
      }}
      className={
        compact
          ? "rounded-full transition-transform hover:scale-110 " +
            (theme === t
              ? "ring-2 ring-white ring-offset-1 ring-offset-black/30"
              : "")
          : "flex w-full items-center justify-between rounded-xl px-2.5 py-2 text-left text-xs font-medium"
      }
      style={{
        background: !compact && theme === t ? "var(--accent-soft)" : undefined,
      }}
    >
      <span className="flex items-center gap-2">
        <span
          className={
            compact
              ? "h-6 w-6 rounded-full"
              : "h-3.5 w-3.5 rounded-full border border-black/15"
          }
          style={{
            background:
              "linear-gradient(135deg," +
              t.sidebar +
              " 50%," +
              t.swatch +
              " 50%)",
          }}
        />
        {!compact && t.name}
      </span>
      {!compact && theme === t && (
        <span className="text-[10px] font-bold accent">Active</span>
      )}
    </button>
  ));
  if (compact) return <div className="grid grid-cols-6 gap-1.5">{choices}</div>;
  return (
    <div
      ref={ref}
      className="relative"
      onKeyDown={(e) => {
        if (e.key === "Escape") set(false);
      }}
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget)) set(false);
      }}
    >
      <button
        aria-expanded={open}
        aria-label="Select color theme"
        onClick={() => set(!open)}
        className="theme-card flex items-center gap-2 rounded-full px-3 py-1.5 text-xs font-semibold"
      >
        <span
          className="h-3 w-3 rounded-full"
          style={{ backgroundColor: "var(--accent)" }}
        ></span>
        <span className="hidden sm:inline theme-name-label">{theme.short}</span>
        <svg
          className="h-3.5 w-3.5"
          style={{ color: "var(--text-muted)" }}
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          viewBox="0 0 24 24"
        >
          <path
            strokeLinecap="round"
            strokeLinejoin="round"
            d="M19 9l-7 7-7-7"
          />
        </svg>
      </button>
      {open && (
        <div className="theme-menu theme-card absolute right-0 mt-2 w-56 rounded-2xl p-2 shadow-xl z-50">
          <div className="px-2.5 py-1.5 text-[10px] font-bold uppercase tracking-wider muted">
            Select Color Theme
          </div>
          {choices}
        </div>
      )}
    </div>
  );
}
