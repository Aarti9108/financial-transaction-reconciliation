import { useNavigate } from "react-router-dom";
import { useState } from "react";
import { ThemeMenu } from "./Theme";
export function Landing() {
  const go = useNavigate();
  return (
    <div id="view-landing" className="min-h-screen flex flex-col">
      <header
        className="sticky top-0 z-40 backdrop-blur-md"
        style={{
          backgroundColor:
            "color-mix(in srgb, var(--bg-canvas) 88%, transparent)",
          borderBottom: "1px solid var(--border-card)",
        }}
      >
        <div className="mx-auto flex max-w-7xl items-center justify-between px-4 py-3.5 sm:px-6 lg:px-8">
          <button
            className="flex items-center gap-3 cursor-pointer"
            onClick={() => go("/")}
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
            <span className="font-display text-xl font-extrabold tracking-tight">
              Ledgerly
            </span>
          </button>

          <nav
            className="hidden md:flex items-center gap-7 text-sm font-medium"
            style={{ color: "var(--text-muted)" }}
          >
            <a href="#features" className="hover:opacity-80 transition">
              Features
            </a>
            <a href="#workflow" className="hover:opacity-80 transition">
              How It Works
            </a>
            <a href="#security" className="hover:opacity-80 transition">
              Access
            </a>
          </nav>

          <div className="flex items-center gap-2.5 sm:gap-3">
            <ThemeMenu />{" "}
            <button
              onClick={() => go("/login")}
              className="hidden sm:block rounded-full px-4 py-2 text-sm font-semibold transition hover:opacity-80"
            >
              Sign In
            </button>
            <button
              onClick={() => go("/dashboard")}
              className="theme-btn-primary rounded-full px-4 py-2 text-sm font-semibold shadow-sm transition active:scale-[0.98]"
            >
              Open Workspace
            </button>
          </div>
        </div>
      </header>

      <section className="mx-auto max-w-7xl px-4 py-14 sm:px-6 lg:px-8 lg:py-20">
        <div className="grid grid-cols-1 items-center gap-12 lg:grid-cols-12">
          <div className="lg:col-span-6 space-y-6">
            <div
              className="inline-flex items-center gap-2 rounded-full px-3.5 py-1.5 text-xs font-bold"
              style={{
                backgroundColor: "var(--accent-soft)",
                color: "var(--accent-ink,var(--accent))",
              }}
            >
              <span
                className="h-2 w-2 rounded-full"
                style={{ backgroundColor: "var(--accent)" }}
              ></span>
              <span>Financial Reconciliation Workspace</span>
            </div>
            <h1 className="font-display text-4xl font-extrabold tracking-tight sm:text-5xl leading-[1.12]">
              Automated Financial Reconciliation, Built for Clear Comparisons
            </h1>
            <p
              className="text-base sm:text-lg leading-relaxed"
              style={{ color: "var(--text-muted)" }}
            >
              Compare bank statements with general ledger exports. Flag amount
              mismatches, missing entries, and duplicates, then inspect both
              records side by side.
            </p>
            <div className="flex flex-wrap items-center gap-3.5 pt-2">
              <button
                onClick={() => go("/dashboard")}
                className="theme-btn-primary inline-flex items-center gap-2 rounded-full px-6 py-3 text-sm font-semibold shadow-md transition active:scale-[0.98]"
              >
                <span>Open Dashboard</span>
                <span>→</span>
              </button>
              <button
                onClick={() => go("/login")}
                className="theme-card inline-flex items-center gap-2 rounded-full px-6 py-3 text-sm font-semibold transition hover:opacity-85"
              >
                <span>Sign In to Workspace</span>
              </button>
            </div>
            <div
              className="flex flex-wrap items-center gap-6 pt-4 text-xs font-medium"
              style={{ color: "var(--text-muted)" }}
            >
              <span className="flex items-center gap-1.5">
                <svg
                  className="h-4 w-4"
                  style={{ color: "var(--matched)" }}
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2.5"
                  viewBox="0 0 24 24"
                >
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    d="M5 13l4 4L19 7"
                  />
                </svg>{" "}
                CSV imports
              </span>
              <span className="flex items-center gap-1.5">
                <svg
                  className="h-4 w-4"
                  style={{ color: "var(--matched)" }}
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2.5"
                  viewBox="0 0 24 24"
                >
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    d="M5 13l4 4L19 7"
                  />
                </svg>{" "}
                Saved runs
              </span>
              <span className="flex items-center gap-1.5">
                <svg
                  className="h-4 w-4"
                  style={{ color: "var(--matched)" }}
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="2.5"
                  viewBox="0 0 24 24"
                >
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    d="M5 13l4 4L19 7"
                  />
                </svg>{" "}
                CSV exports
              </span>
            </div>
          </div>

          <div className="lg:col-span-6">
            <div className="theme-card rounded-3xl p-6 shadow-xl">
              <div className="mb-5 flex items-center justify-between">
                <div>
                  <div
                    className="text-[11px] font-bold uppercase tracking-wider"
                    style={{ color: "var(--accent-ink,var(--accent))" }}
                  >
                    SAMPLE RECONCILIATION PREVIEW
                  </div>
                  <div className="font-display text-lg font-extrabold">
                    Run #18 · Dec 16 Batch
                  </div>
                </div>
                <span
                  className="rounded-full px-3 py-1 text-xs font-bold"
                  style={{
                    backgroundColor: "var(--matched-tint)",
                    color: "var(--matched-text)",
                  }}
                >
                  95.1% Match Rate
                </span>
              </div>

              <div className="mb-5 grid grid-cols-3 gap-3">
                <div className="theme-card-subtle rounded-2xl p-3.5">
                  <div
                    className="text-[11px] font-medium"
                    style={{ color: "var(--text-muted)" }}
                  >
                    Volume
                  </div>
                  <div className="font-display text-lg font-extrabold">
                    $4.82M
                  </div>
                </div>
                <div className="theme-card-subtle rounded-2xl p-3.5">
                  <div
                    className="text-[11px] font-medium"
                    style={{ color: "var(--text-muted)" }}
                  >
                    Matched
                  </div>
                  <div
                    className="font-display text-lg font-extrabold"
                    style={{ color: "var(--matched-text)" }}
                  >
                    811
                  </div>
                </div>
                <div className="theme-card-subtle rounded-2xl p-3.5">
                  <div
                    className="text-[11px] font-medium"
                    style={{ color: "var(--text-muted)" }}
                  >
                    Exceptions
                  </div>
                  <div
                    className="font-display text-lg font-extrabold"
                    style={{ color: "var(--exception-text)" }}
                  >
                    15
                  </div>
                </div>
              </div>

              <div className="mb-4 flex h-9 w-full overflow-hidden rounded-xl text-xs font-bold">
                <div
                  className="flex items-center justify-center px-3"
                  style={{
                    width: "72%",
                    backgroundColor: "var(--matched-tint)",
                    color: "var(--matched-text)",
                  }}
                >
                  95.1% Matched
                </div>
                <div
                  className="flex flex-1 items-center justify-center px-2"
                  style={{
                    backgroundColor: "var(--exception-tint)",
                    color: "var(--exception-text)",
                  }}
                >
                  3 Flags
                </div>
              </div>

              <div className="space-y-2 mb-5">
                <div className="theme-card-subtle flex items-center justify-between rounded-xl px-3.5 py-2.5 text-xs">
                  <span className="font-medium truncate">
                    Amount mismatch in transaction #TXN7842
                  </span>
                  <span
                    className="font-bold shrink-0 ml-2"
                    style={{ color: "var(--exception-text)" }}
                  >
                    $18.00 diff
                  </span>
                </div>
                <div className="theme-card-subtle flex items-center justify-between rounded-xl px-3.5 py-2.5 text-xs">
                  <span className="font-medium truncate">
                    Missing entry in ledger #LED5591
                  </span>
                  <span
                    className="font-bold shrink-0 ml-2"
                    style={{ color: "var(--exception-text)" }}
                  >
                    $645.50
                  </span>
                </div>
              </div>

              <div className="flex items-center justify-between gap-3">
                <button
                  onClick={() => go("/reconciliation")}
                  className="theme-btn-primary flex-1 rounded-xl py-2.5 text-xs font-semibold"
                >
                  Try CSV Workspace →
                </button>
                <button
                  onClick={() => go("/reports")}
                  className="theme-card-subtle flex-1 rounded-xl py-2.5 text-xs font-semibold"
                >
                  View Run History
                </button>
              </div>
            </div>
          </div>
        </div>
      </section>

      <section
        id="features"
        className="mx-auto max-w-7xl px-4 py-14 sm:px-6 lg:px-8"
      >
        <div className="mb-10 text-center max-w-2xl mx-auto">
          <div
            className="text-xs font-bold uppercase tracking-widest mb-2"
            style={{ color: "var(--accent-ink,var(--accent))" }}
          >
            PLATFORM CAPABILITIES
          </div>
          <h2 className="font-display text-3xl font-extrabold tracking-tight">
            Tools for comparing transactions and reviewing results
          </h2>
          <p className="mt-2 text-sm" style={{ color: "var(--text-muted)" }}>
            Purpose-built workflows for controllers, senior accountants, and
            external auditors.
          </p>
        </div>
        <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-3">
          <div className="theme-card rounded-2xl p-6">
            <div
              className="mb-4 flex h-11 w-11 items-center justify-center rounded-xl"
              style={{
                backgroundColor: "var(--accent-soft)",
                color: "var(--accent-ink,var(--accent))",
              }}
            >
              <svg
                className="h-6 w-6"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.9"
                viewBox="0 0 24 24"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  d="M7 16V4m0 0L3 8m4-4l4 4m6 0v12m0 0l4-4m-4 4l-4-4"
                />
              </svg>
            </div>
            <h3 className="font-display text-base font-bold">
              Automated CSV Matching
            </h3>
            <p
              className="mt-1.5 text-sm"
              style={{ color: "var(--text-muted)" }}
            >
              Drag and drop statement and ledger exports to compare transaction
              references.
            </p>
          </div>
          <div className="theme-card rounded-2xl p-6">
            <div
              className="mb-4 flex h-11 w-11 items-center justify-center rounded-xl"
              style={{
                backgroundColor: "var(--exception-tint)",
                color: "var(--exception)",
              }}
            >
              <svg
                className="h-6 w-6"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.9"
                viewBox="0 0 24 24"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z"
                />
              </svg>
            </div>
            <h3 className="font-display text-base font-bold">
              Discrepancy Investigation
            </h3>
            <p
              className="mt-1.5 text-sm"
              style={{ color: "var(--text-muted)" }}
            >
              Review bank and ledger snapshots side by side, including duplicate
              entries.
            </p>
          </div>
          <div className="theme-card rounded-2xl p-6">
            <div
              className="mb-4 flex h-11 w-11 items-center justify-center rounded-xl"
              style={{
                backgroundColor: "var(--matched-tint)",
                color: "var(--matched)",
              }}
            >
              <svg
                className="h-6 w-6"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.9"
                viewBox="0 0 24 24"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586L18 8.414V19a2 2 0 01-2 2z"
                />
              </svg>
            </div>
            <h3 className="font-display text-base font-bold">
              History & Reports
            </h3>
            <p
              className="mt-1.5 text-sm"
              style={{ color: "var(--text-muted)" }}
            >
              Browse past runs, preview summaries and export results as CSV.
            </p>
          </div>
          <div className="theme-card rounded-2xl p-6">
            <div
              className="mb-4 flex h-11 w-11 items-center justify-center rounded-xl"
              style={{
                backgroundColor: "var(--accent-soft)",
                color: "var(--accent-ink,var(--accent))",
              }}
            >
              <svg
                className="h-6 w-6"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.9"
                viewBox="0 0 24 24"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  d="M12 4.354a4 4 0 110 5.292M15 21H3v-1a6 6 0 0112 0v1zm0 0h6v-1a6 6 0 00-9-5.197"
                />
              </svg>
            </div>
            <h3 className="font-display text-base font-bold">
              Role-Based Access Control (RBAC)
            </h3>
            <p
              className="mt-1.5 text-sm"
              style={{ color: "var(--text-muted)" }}
            >
              Separate permissions for administrators, analysts and viewers.
            </p>
          </div>
          <div className="theme-card rounded-2xl p-6">
            <div
              className="mb-4 flex h-11 w-11 items-center justify-center rounded-xl"
              style={{
                backgroundColor: "var(--matched-tint)",
                color: "var(--matched)",
              }}
            >
              <svg
                className="h-6 w-6"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.9"
                viewBox="0 0 24 24"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  d="M9 19v-6a2 2 0 00-2-2H5a2 2 0 00-2 2v6m6 0V9a2 2 0 012-2h2a2 2 0 012 2v10m-6 0h6m0 0v-4a2 2 0 012-2h2a2 2 0 012 2v4"
                />
              </svg>
            </div>
            <h3 className="font-display text-base font-bold">
              Transaction Analytics
            </h3>
            <p
              className="mt-1.5 text-sm"
              style={{ color: "var(--text-muted)" }}
            >
              Track reference checks, match rates and transaction totals by
              currency.
            </p>
          </div>
          <div className="theme-card rounded-2xl p-6">
            <div
              className="mb-4 flex h-11 w-11 items-center justify-center rounded-xl"
              style={{
                backgroundColor: "var(--exception-tint)",
                color: "var(--exception)",
              }}
            >
              <svg
                className="h-6 w-6"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.9"
                viewBox="0 0 24 24"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  d="M12 15v2m-6 4h12a2 2 0 002-2v-6a2 2 0 00-2-2H6a2 2 0 00-2 2v6a2 2 0 002 2zm10-10V7a4 4 0 00-8 0v4h8z"
                />
              </svg>
            </div>
            <h3 className="font-display text-base font-bold">
              Session Controls
            </h3>
            <p
              className="mt-1.5 text-sm"
              style={{ color: "var(--text-muted)" }}
            >
              Sign in with a time-limited session and sign out from the
              workspace.
            </p>
          </div>
        </div>
      </section>

      <section
        id="workflow"
        className="mx-auto max-w-7xl px-4 py-14 sm:px-6 lg:px-8"
      >
        <div className="theme-card rounded-3xl p-8 sm:p-10">
          <div className="mb-8 text-center">
            <div
              className="text-xs font-bold uppercase tracking-widest mb-2"
              style={{ color: "var(--accent-ink,var(--accent))" }}
            >
              HOW IT WORKS
            </div>
            <h2 className="font-display text-2xl sm:text-3xl font-extrabold">
              From raw CSVs to reconciliation reports in 3 steps
            </h2>
          </div>
          <div className="grid grid-cols-1 gap-6 md:grid-cols-3">
            <div className="theme-card-subtle rounded-2xl p-6">
              <div
                className="mb-3 inline-flex h-8 w-8 items-center justify-center rounded-full text-xs font-extrabold"
                style={{
                  backgroundColor: "var(--accent)",
                  color: "var(--accent-text)",
                }}
              >
                1
              </div>
              <h3 className="font-display text-base font-bold">
                Upload Bank & Ledger CSVs
              </h3>
              <p
                className="mt-1.5 text-sm"
                style={{ color: "var(--text-muted)" }}
              >
                Drop your CSV files or select two previously imported batches.
              </p>
            </div>
            <div className="theme-card-subtle rounded-2xl p-6">
              <div
                className="mb-3 inline-flex h-8 w-8 items-center justify-center rounded-full text-xs font-extrabold"
                style={{
                  backgroundColor: "var(--accent)",
                  color: "var(--accent-text)",
                }}
              >
                2
              </div>
              <h3 className="font-display text-base font-bold">
                Auto-Match & Flag Exceptions
              </h3>
              <p
                className="mt-1.5 text-sm"
                style={{ color: "var(--text-muted)" }}
              >
                Compare transactions by reference and identify differences in
                amounts, currencies, dates and statuses.
              </p>
            </div>
            <div className="theme-card-subtle rounded-2xl p-6">
              <div
                className="mb-3 inline-flex h-8 w-8 items-center justify-center rounded-full text-xs font-extrabold"
                style={{
                  backgroundColor: "var(--accent)",
                  color: "var(--accent-text)",
                }}
              >
                3
              </div>
              <h3 className="font-display text-base font-bold">
                Investigate & Export Reports
              </h3>
              <p
                className="mt-1.5 text-sm"
                style={{ color: "var(--text-muted)" }}
              >
                Inspect flagged records and export results for review.
              </p>
            </div>
          </div>
        </div>
      </section>

      <section
        id="security"
        className="mx-auto max-w-7xl px-4 py-10 sm:px-6 lg:px-8"
      >
        <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
          <div className="theme-card flex items-center justify-center gap-2.5 rounded-2xl px-4 py-4 text-xs font-bold">
            <span
              className="h-2.5 w-2.5 rounded-full"
              style={{ backgroundColor: "var(--matched)" }}
            ></span>{" "}
            Role-based access
          </div>
          <div className="theme-card flex items-center justify-center gap-2.5 rounded-2xl px-4 py-4 text-xs font-bold">
            <span
              className="h-2.5 w-2.5 rounded-full"
              style={{ backgroundColor: "var(--accent)" }}
            ></span>{" "}
            Session expiry
          </div>
          <div className="theme-card flex items-center justify-center gap-2.5 rounded-2xl px-4 py-4 text-xs font-bold">
            <span
              className="h-2.5 w-2.5 rounded-full"
              style={{ backgroundColor: "var(--matched)" }}
            ></span>{" "}
            Admin controls
          </div>
          <div className="theme-card flex items-center justify-center gap-2.5 rounded-2xl px-4 py-4 text-xs font-bold">
            <span
              className="h-2.5 w-2.5 rounded-full"
              style={{ backgroundColor: "var(--accent)" }}
            ></span>{" "}
            Account deactivation
          </div>
        </div>
      </section>

      <footer
        className="mt-auto border-t py-6 text-center text-xs"
        style={{
          borderColor: "var(--border-card)",
          color: "var(--text-muted)",
        }}
      >
        © 2026 Ledgerly · Financial Reconciliation Platform
      </footer>
    </div>
  );
}
export function Login({
  submit,
  message,
}: {
  submit: (email: string, password: string) => Promise<void>;
  message: string;
}) {
  const go = useNavigate();
  const [visible, toggle] = useState(false);
  const [busy, setBusy] = useState(false);
  return (
    <div id="view-login" className="flex min-h-screen flex-col">
      <header className="flex items-center justify-between px-6 py-4">
        <button
          className="flex items-center gap-2.5 cursor-pointer"
          onClick={() => go("/")}
        >
          <div
            className="flex h-9 w-9 items-center justify-center rounded-xl"
            style={{ backgroundColor: "var(--accent-soft)" }}
          >
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none">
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
          <span className="font-display text-lg font-extrabold">Ledgerly</span>
        </button>
        <div className="flex items-center gap-3">
          <ThemeMenu />{" "}
          <button
            onClick={() => go("/")}
            className="text-xs font-semibold hover:underline"
            style={{ color: "var(--text-muted)" }}
          >
            ← Back to Home
          </button>
        </div>
      </header>

      <div className="flex flex-1 items-center justify-center px-4 py-10">
        <div className="theme-card w-full max-w-md rounded-3xl p-7 sm:p-8 shadow-xl">
          <div id="loginStep1">
            <div className="mb-6 text-center">
              <h1 className="font-display text-2xl font-extrabold">
                Sign in to Ledgerly
              </h1>
              <p
                className="mt-1 text-xs"
                style={{ color: "var(--text-muted)" }}
              >
                Financial reconciliation workspace
              </p>
            </div>

            <form
              onSubmit={async (e) => {
                e.preventDefault();
                const data = new FormData(e.currentTarget);
                setBusy(true);
                try {
                  await submit(
                    String(data.get("email")),
                    String(data.get("password")),
                  );
                } finally {
                  setBusy(false);
                }
              }}
              className="space-y-4"
            >
              <div>
                <label
                  htmlFor="loginEmail"
                  className="mb-1.5 block text-xs font-semibold"
                >
                  Work Email
                </label>
                <input
                  id="loginEmail"
                  type="email"
                  required
                  name="email"
                  autoComplete="username"
                  className="theme-input w-full rounded-xl px-3.5 py-2.5 text-sm outline-none"
                />
              </div>
              <div>
                <div className="mb-1.5 flex items-center justify-between">
                  <label
                    htmlFor="loginPassword"
                    className="text-xs font-semibold"
                  >
                    Password
                  </label>
                </div>
                <div className="relative">
                  <input
                    id="loginPassword"
                    type={visible ? "text" : "password"}
                    required
                    name="password"
                    maxLength={256}
                    autoComplete="current-password"
                    className="theme-input w-full rounded-xl px-3.5 py-2.5 pr-16 text-sm outline-none"
                  />
                  <button
                    type="button"
                    onClick={() => toggle(!visible)}
                    id="togglePwdBtn"
                    className="absolute right-3 top-1/2 -translate-y-1/2 text-xs font-semibold"
                    style={{ color: "var(--text-muted)" }}
                  >
                    {visible ? "Hide" : "Show"}
                  </button>
                </div>
              </div>
              {message && <p role="alert">{message}</p>}
              <button
                disabled={busy}
                type="submit"
                className="theme-btn-primary w-full rounded-xl py-2.5 text-sm font-semibold shadow-sm transition active:scale-[0.98]"
              >
                {busy ? "Signing in…" : "Sign In →"}
              </button>
            </form>
          </div>
        </div>
      </div>
    </div>
  );
}
