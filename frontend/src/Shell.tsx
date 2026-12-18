import { useState, useEffect, useRef } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { ThemeMenu, useTheme } from "./Theme";
import type { User } from "./api";
export function Shell({ user, logout }: { user: User; logout: () => void }) {
  const go = useNavigate(),
    theme = useTheme();
  const write = user.role !== "VIEWER";
  const [open, set] = useState(false);
  const search = useRef<HTMLInputElement>(null);
  const sidebar = useRef<HTMLElement>(null);
  useEffect(() => {
    function key(e: KeyboardEvent) {
      if (e.key === "Escape") set(false);
      if (e.ctrlKey && e.key === "k") {
        e.preventDefault();
        search.current?.focus();
      }
    }
    const resize = () => {
      if (window.innerWidth >= 1024) set(false);
    };
    window.addEventListener("resize", resize);
    window.addEventListener("keydown", key);
    return () => {
      window.removeEventListener("resize", resize);
      window.removeEventListener("keydown", key);
    };
  }, []);
  useEffect(() => {
    if (open) sidebar.current?.querySelector("button")?.focus();
  }, [open]);
  return (
    <div id="app-shell" className="flex min-h-screen w-full overflow-x-hidden">
      {open && (
        <div
          className="fixed inset-0 z-40 bg-black/50 lg:hidden"
          onClick={() => set(false)}
        />
      )}
      <aside
        id="sidebar"
        ref={sidebar}
        className={
          (open ? "" : "-translate-x-full max-lg:invisible ") +
          "theme-sidebar fixed inset-y-0 left-0 z-50 flex w-64 flex-col justify-between overflow-y-auto lg:relative lg:translate-x-0 transition-transform duration-200 ease-out shrink-0"
        }
      >
        <svg
          className="pointer-events-none absolute bottom-0 left-0 w-full opacity-90"
          viewBox="0 0 260 140"
          fill="none"
        >
          <path
            d="M0 60C55 30 110 95 170 72C210 56 238 40 260 52V140H0V60Z"
            fill="var(--bg-sidebar-wave)"
          />
          <path
            d="M0 95C65 72 135 125 205 92C230 80 248 75 260 80V140H0V95Z"
            fill="var(--bg-sidebar-wave)"
          />
        </svg>

        <div className="relative z-10 p-5">
          <div className="mb-7 flex items-center justify-between">
            <button
              className="flex items-center gap-3 cursor-pointer"
              onClick={() => {
                go("/dashboard");
                set(false);
              }}
            >
              <div
                className="flex h-9 w-9 items-center justify-center rounded-xl"
                style={{ backgroundColor: "var(--accent-soft)" }}
              >
                <svg width="22" height="22" viewBox="0 0 24 24" fill="none">
                  <path
                    d="M4 7.5L13.5 4L20 6.5L10.5 10L4 7.5Z"
                    fill="var(--accent)"
                  />
                  <path
                    d="M4 12.5L13.5 9L20 11.5L10.5 15L4 12.5Z"
                    fill="var(--accent)"
                    fillOpacity="0.72"
                  />
                  <path
                    d="M4 17.5L13.5 14L20 16.5L10.5 20L4 17.5Z"
                    fill="var(--accent)"
                    fillOpacity="0.45"
                  />
                </svg>
              </div>
              <span
                className="font-display text-xl font-extrabold tracking-tight"
                style={{ color: "var(--text-sidebar)" }}
              >
                Ledgerly
              </span>
            </button>
            <button
              aria-label="Close navigation"
              onClick={() => set(false)}
              className="rounded-lg p-1.5 lg:hidden"
              style={{ color: "var(--text-sidebar-muted)" }}
            >
              <svg
                className="h-5 w-5"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                viewBox="0 0 24 24"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  d="M6 18L18 6M6 6l12 12"
                />
              </svg>
            </button>
          </div>

          <nav className="space-y-1.5">
            <NavLink
              to="/dashboard"
              onClick={() => set(false)}
              className="nav-item flex w-full items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-semibold transition"
            >
              <svg
                className="h-5 w-5 shrink-0"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.8"
                viewBox="0 0 24 24"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  d="M3 10.5L12 3l9 7.5V20a1 1 0 01-1 1h-5.5v-6.5h-5V21H4a1 1 0 01-1-1v-9.5z"
                />
              </svg>
              <span>Dashboard</span>
            </NavLink>
            {write && (
              <NavLink
                to="/reconciliation"
                onClick={() => set(false)}
                className="nav-item flex w-full items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-medium transition"
              >
                <svg
                  className="h-5 w-5 shrink-0"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.8"
                  viewBox="0 0 24 24"
                >
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    d="M7 16V4m0 0L3 8m4-4l4 4m6 0v12m0 0l4-4m-4 4l-4-4"
                  />
                </svg>
                <span>Reconciliation</span>
              </NavLink>
            )}{" "}
            <NavLink
              to="/investigation"
              onClick={() => set(false)}
              className="nav-item flex w-full items-center justify-between rounded-xl px-3.5 py-2.5 text-sm font-medium transition"
            >
              <span className="flex items-center gap-3">
                <svg
                  className="h-5 w-5 shrink-0"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.8"
                  viewBox="0 0 24 24"
                >
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    d="M12 9v2m0 4h.01M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z"
                  />
                </svg>
                <span>Investigation</span>
              </span>
            </NavLink>{" "}
            <NavLink
              to="/reports"
              onClick={() => set(false)}
              className="nav-item flex w-full items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-medium transition"
            >
              <svg
                className="h-5 w-5 shrink-0"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.8"
                viewBox="0 0 24 24"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  d="M9 19v-6a2 2 0 00-2-2H5a2 2 0 00-2 2v6m6 0V9a2 2 0 012-2h2a2 2 0 012 2v10m-6 0h6m0 0v-4a2 2 0 012-2h2a2 2 0 012 2v4"
                />
              </svg>
              <span>Reports & History</span>
            </NavLink>
            {user.role === "ADMIN" && (
              <NavLink
                to="/admin"
                onClick={() => set(false)}
                className="nav-item flex w-full items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-medium transition"
              >
                <svg
                  className="h-5 w-5 shrink-0"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.8"
                  viewBox="0 0 24 24"
                >
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    d="M12 4.354a4 4 0 110 5.292M15 21H3v-1a6 6 0 0112 0v1zm0 0h6v-1a6 6 0 00-9-5.197"
                  />
                </svg>
                <span>Admin Panel</span>
              </NavLink>
            )}
          </nav>
        </div>

        <div className="relative z-10 p-4 space-y-3">
          <div
            className="rounded-2xl p-3"
            style={{
              backgroundColor: "var(--bg-sidebar-hover)",
              border: "1px solid var(--border-sidebar)",
            }}
          >
            <div className="mb-2 flex items-center justify-between">
              <span
                className="text-[10px] font-bold uppercase tracking-wider"
                style={{ color: "var(--text-sidebar-muted)" }}
              >
                Theme
              </span>
              <span
                className="theme-name-label text-[11px] font-semibold"
                style={{ color: "var(--text-sidebar)" }}
              >
                {theme.short}
              </span>
            </div>
            <ThemeMenu compact />
          </div>

          <div className="flex items-center justify-between gap-2 text-xs">
            <button
              onClick={() => go("/")}
              className="nav-item flex-1 rounded-xl px-2.5 py-2 text-center font-medium"
            >
              Landing Page
            </button>
            <button
              onClick={logout}
              className="nav-item flex-1 rounded-xl px-2.5 py-2 text-center font-medium"
            >
              Sign Out
            </button>
          </div>
        </div>
      </aside>

      <div inert={open} className="flex min-w-0 flex-1 flex-col">
        <header
          className="sticky top-0 z-30 flex items-center justify-between gap-3 px-4 py-3.5 sm:px-6 lg:px-8"
          style={{
            backgroundColor: "var(--bg-canvas)",
            borderBottom: "1px solid var(--border-card)",
          }}
        >
          <div className="flex flex-1 items-center gap-3">
            <button
              aria-label="Open navigation"
              onClick={() => set(true)}
              className="theme-card flex h-10 w-10 shrink-0 items-center justify-center rounded-xl lg:hidden"
            >
              <svg
                className="h-5 w-5"
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                viewBox="0 0 24 24"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  d="M4 6h16M4 12h16M4 18h16"
                />
              </svg>
            </button>

            <form
              className="relative w-full max-w-md"
              onSubmit={(e) => {
                e.preventDefault();
                go(
                  "/reports?q=" +
                    encodeURIComponent(search.current?.value.trim() ?? ""),
                );
              }}
            >
              <svg
                className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2"
                style={{ color: "var(--text-muted)" }}
                fill="none"
                stroke="currentColor"
                strokeWidth="2"
                viewBox="0 0 24 24"
              >
                <circle cx="11" cy="11" r="7" />
                <path strokeLinecap="round" d="M20 20l-3.5-3.5" />
              </svg>
              <input
                id="globalSearch"
                type="search"
                placeholder="Search runs or files..."
                ref={search}
                aria-label="Search runs or files"
                className="theme-input w-full rounded-full py-2 pl-10 sm:pr-16 text-sm outline-none"
              />
              <span
                className="hidden sm:block pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 rounded-md px-2 py-0.5 text-[10px] font-bold"
                style={{
                  backgroundColor: "var(--bg-card-subtle)",
                  color: "var(--text-muted)",
                  border: "1px solid var(--border-card)",
                }}
              >
                Ctrl K
              </span>
            </form>
          </div>

          <div className="flex items-center gap-2.5">
            <ThemeMenu />
            <button
              aria-label="Investigate discrepancies"
              onClick={() => go("/investigation")}
              className="theme-card relative flex h-10 w-10 items-center justify-center rounded-full"
            >
              <svg
                className="h-5 w-5"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.8"
                viewBox="0 0 24 24"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  d="M15 17h5l-1.4-1.4A2 2 0 0118 14.2V11a6 6 0 10-12 0v3.2c0 .5-.2 1-.6 1.4L4 17h5m6 0v1a3 3 0 11-6 0v-1m6 0H9"
                />
              </svg>
            </button>

            <details className="relative">
              <summary className="theme-card cursor-pointer flex items-center gap-2 rounded-full py-1 pl-1 pr-3">
                <div
                  className="flex h-8 w-8 items-center justify-center rounded-full text-xs font-bold text-white"
                  style={{ backgroundColor: "var(--accent)" }}
                >
                  {user.email.slice(0, 2).toUpperCase()}
                </div>
                <span className="hidden md:inline text-xs font-semibold">
                  {user.email.split("@")[0].slice(0, 16)}
                </span>
              </summary>
              <div className="theme-card absolute right-0 mt-2 rounded-xl p-4 text-xs w-52">
                {user.email}
                <p className="my-2">{user.role}</p>
                <button className="secondary" onClick={logout}>
                  Sign Out
                </button>
              </div>
            </details>
          </div>
        </header>
        <main className="app-page mx-auto w-full max-w-[1440px] flex-1 px-4 py-6 sm:px-6 lg:px-8 space-y-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
