import { useCallback, useState, useRef, useEffect } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, type Day, type Run, type Batch } from "./api";
import {
  useData,
  State,
  Heading,
  NewRun,
  Download,
  files,
  date,
  money,
  percent,
  label,
  Badge,
} from "./ui";
import { Icon } from "./Icons";

const load = async () => {
  const [runs, batches, days] = await Promise.all([
    api.runs(),
    api.batches(),
    api.trends(),
  ]);
  return { runs, batches, days };
};
const colors = [
  "var(--exception)",
  "var(--accent)",
  "var(--matched)",
  "var(--text-muted)",
  "#a855f7",
  "#eab308",
  "#0891b2",
];
function Ring({
  parts,
  center,
  caption,
}: {
  parts: [string, number][];
  center: string;
  caption: string;
}) {
  const total = parts.reduce((sum, p) => sum + p[1], 0);
  return (
    <div
      className={
        "mt-4 flex items-center gap-5 " +
        (caption === "Exceptions" ? "flex-col" : "flex-wrap")
      }
    >
      <div
        className={
          "relative shrink-0 " +
          (caption === "Exceptions" ? "h-40 w-40" : "h-36 w-36")
        }
      >
        <svg
          viewBox="0 0 120 120"
          className="w-full h-full -rotate-90"
          aria-hidden
        >
          <circle
            cx="60"
            cy="60"
            r="46"
            fill="none"
            stroke="var(--chart-grid)"
            strokeWidth="14"
          />
          {total > 0 &&
            parts.map(([name, n], i) => (
              <circle
                key={name}
                cx="60"
                cy="60"
                r="46"
                strokeWidth="14"
                fill="none"
                pathLength="100"
                stroke={name === "Matched" ? "var(--matched)" : colors[i]}
                strokeDasharray={(100 * n) / total + " 100"}
                strokeDashoffset={
                  (-100 * parts.slice(0, i).reduce((t, p) => t + p[1], 0)) /
                  total
                }
                className="transition-all duration-500"
              />
            ))}
        </svg>
        <div className="absolute inset-0 flex flex-col items-center justify-center">
          <b className="font-display text-xl">{center}</b>
          <span className="muted text-xs">{caption}</span>
        </div>
      </div>
      <div
        className={
          "space-y-2 text-xs " +
          (caption === "Exceptions"
            ? "grid grid-cols-2 items-end gap-x-3"
            : "flex-1")
        }
      >
        {parts.map(([name, n], i) => (
          <p key={name}>
            <span
              className="inline-block w-2 h-2 rounded-full mr-1"
              style={{
                background: name === "Matched" ? "var(--matched)" : colors[i],
              }}
            />
            {label(name)} · {n}{" "}
            {total > 0 && "(" + percent((n * 100) / total) + ")"}
          </p>
        ))}
      </div>
    </div>
  );
}
function Trend({ days, compact = false }: { days: Day[]; compact?: boolean }) {
  const data = days.slice(-7);
  const [focus, set] = useState<Day>();
  if (!data.length)
    return <p className="muted my-6">No runs in this period.</p>;
  const max = Math.max(1, ...data.map((d) => d.reference_checks));
  const x = (i: number) =>
    data.length === 1 ? 310 : 70 + (i * 490) / (data.length - 1);
  const y = (day: Day) =>
    175 - 145 * (compact ? day.match_rate / 100 : day.reference_checks / max);
  const line = data.map((day, i) => x(i) + "," + y(day)).join(" ");
  const current = focus || data[data.length - 1];
  return (
    <div className="mt-4">
      <svg
        viewBox="0 0 600 205"
        className="w-full overflow-visible"
        role="group"
        aria-label={compact ? "Match rate" : "Reference checks"}
      >
        <defs>
          <linearGradient id="area" x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="var(--accent)" stopOpacity=".26" />
            <stop offset="100%" stopColor="var(--accent)" stopOpacity=".01" />
          </linearGradient>
        </defs>
        {[0, 1, 2, 3].map((i) => (
          <g key={i}>
            <line
              x1="40"
              x2="580"
              y1={30 + (i * 145) / 3}
              y2={30 + (i * 145) / 3}
              stroke="var(--chart-grid)"
              strokeDasharray="3 3"
            />
            <text fill="var(--text-muted)" fontSize="14" y={35 + (i * 145) / 3}>
              {compact
                ? Math.round(100 - (i * 100) / 3) + "%"
                : Number(((max * (3 - i)) / 3).toFixed(1)).toLocaleString(
                    "en",
                    { notation: "compact" },
                  )}
            </text>
          </g>
        ))}
        <polygon
          fill="url(#area)"
          points={line + " " + x(data.length - 1) + ",175 " + x(0) + ",175"}
        />
        <polyline
          points={line}
          strokeWidth="3"
          stroke="var(--accent)"
          fill="none"
          strokeLinejoin="round"
        />
        {data.map((day, i) => (
          <g
            key={day.day}
            tabIndex={0}
            onFocus={() => set(day)}
            onMouseEnter={() => set(day)}
            onClick={() => set(day)}
            aria-label={day.day + " " + percent(day.match_rate)}
          >
            <circle
              r="6"
              fill="var(--accent)"
              stroke="var(--bg-card)"
              strokeWidth="2"
              cx={x(i)}
              cy={y(day)}
            />
            <text
              x={x(i)}
              y="197"
              textAnchor="middle"
              fontSize="14"
              fill="var(--text-muted)"
            >
              {day.day.slice(5)}
            </text>
          </g>
        ))}
      </svg>
      <p className="text-xs muted mt-3">
        {current.day} · {current.reference_checks}{" "}
        {current.reference_checks === 1 ? "check" : "checks"} ·{" "}
        {percent(current.match_rate)} matched
      </p>
    </div>
  );
}
function Breakdown({ id }: { id: number }) {
  const q = useData(useCallback(() => api.stats(id), [id]));
  if (!q.data) return <State {...q} />;
  return (
    <Ring
      parts={Object.entries(q.data.discrepancy_distribution).filter(
        ([, n]) => n > 0,
      )}
      center={String(q.data.unmatched_count)}
      caption="Exceptions"
    />
  );
}
function Totals() {
  const q = useData(api.totals);
  return (
    <details className="card">
      <summary className="font-display font-bold">
        Transaction totals by currency and source
      </summary>
      {!q.data ? (
        <State {...q} />
      ) : !q.data.length ? (
        <p>No transactions yet.</p>
      ) : (
        <div className="overflow-auto">
          <table>
            <thead>
              <tr>
                <th>Source</th>
                <th>Status</th>
                <th>Transactions</th>
                <th>Total</th>
              </tr>
            </thead>
            <tbody>
              {q.data.map((g) => (
                <tr key={JSON.stringify(g)}>
                  <td>{g.source}</td>
                  <td>{g.status}</td>
                  <td>{g.transaction_count}</td>
                  <td>{money(g.currency, g.total_amount)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </details>
  );
}
export function Dashboard({ write }: { write: boolean }) {
  const q = useData(load),
    summary = useData(api.summary);
  if (!summary.data) return <State {...summary} />;
  if (!q.data) return <State {...q} />;
  const s = summary.data,
    r = s.latest_run,
    { runs, batches, days } = q.data;
  const cards = [
    [
      "Total Transactions",
      s.total_transactions,
      s.total_import_batches + " import batches",
    ],
    ["Match Rate", r ? percent(s.match_rate) : "—", "Latest run"],
    ["Discrepancies", r?.discrepancy_count ?? "—", "Latest run"],
    ["Total Runs", s.total_reconciliation_runs, "Saved comparisons"],
  ];
  return (
    <>
      <Heading
        label="OVERVIEW"
        title="Financial Analytics & Overview"
        description="Reconciliation health across imported bank and ledger files"
      >
        {write && <NewRun />}
      </Heading>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {cards.map(([name, value, detail], i) => (
          <div className="theme-card rounded-2xl p-5" key={name}>
            <div className="row justify-between muted text-xs font-semibold">
              {name}
              {r && i > 0 && i < 3 && (
                <span className={"badge " + (i === 1 ? "good" : "warn")}>
                  #{r.id}
                </span>
              )}
            </div>
            <div className="font-display mt-2 text-2xl font-extrabold">
              {value}
            </div>
            <p className="muted mt-1 text-xs">{detail}</p>
          </div>
        ))}
      </div>
      <div className="grid gap-6 lg:grid-cols-12">
        <section className="card lg:col-span-8">
          <h2>Reconciliation Volume & Match Rate Trend</h2>
          <p className="muted text-xs">
            Reference checks · Last seven active days (UTC)
          </p>
          <Trend days={days} />
        </section>
        <section className="card lg:col-span-4">
          <h2>Exception Breakdown</h2>
          <p className="muted text-xs">Latest run</p>
          {r ? <Breakdown id={r.id} /> : <p>No runs yet.</p>}
        </section>
      </div>
      <div className="grid gap-6 lg:grid-cols-12">
        <section className="card lg:col-span-8 overflow-auto">
          <div className="row justify-between mb-4">
            <h2>Recent Reconciliation Runs</h2>
            <Link className="accent text-xs font-bold" to="/reports">
              View Full History →
            </Link>
          </div>
          {!runs.length ? (
            <p>No runs yet.</p>
          ) : (
            <table>
              <thead>
                <tr>
                  {[
                    "Run ID",
                    "Files Compared",
                    "Matched",
                    "Exceptions",
                    "Action",
                  ].map((x) => (
                    <th key={x}>{x}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {runs.slice(0, 5).map((run) => (
                  <tr key={run.id}>
                    <td>#{run.id}</td>
                    <td>{files(run, batches)}</td>
                    <td>{run.matched_count}</td>
                    <td>{run.discrepancy_count}</td>
                    <td>
                      <Link className="accent" to={"/reports?run=" + run.id}>
                        Review →
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
        <section className="card lg:col-span-4 space-y-3">
          <h2>Quick Actions</h2>
          {write && (
            <Link className="quick" to="/reconciliation">
              <div>
                New CSV Comparison<p>Upload bank & ledger files</p>
              </div>
              →
            </Link>
          )}
          <Link className="quick" to="/investigation">
            <div>
              Investigate Exceptions<p>Review flagged mismatches</p>
            </div>
            →
          </Link>
          {r && (
            <div className="quick">
              <div>
                Latest Report<p>Run #{r.id}</p>
              </div>
              <Download id={r.id} />
            </div>
          )}
        </section>
      </div>
      <Totals />
    </>
  );
}

function Recent({ id }: { id: number }) {
  const q = useData(
    useCallback(
      () =>
        api.results(id, { limit: 3, discrepancies: true }).then((r) => r.rows),
      [id],
    ),
  );
  if (!q.data) return <State {...q} />;
  const rows = q.data.filter((r) => r.status !== "MATCHED").slice(0, 3);
  return (
    <section className="card space-y-3">
      <div className="row justify-between">
        <h2>Run #{id} Exceptions</h2>
        <Link to={"/investigation?run=" + id} className="accent text-xs">
          View All →
        </Link>
      </div>
      {!rows.length && <p>No exceptions.</p>}
      {rows.map((row) => (
        <Link
          className="quick"
          key={row.id}
          to={"/investigation?run=" + id + "&item=" + row.id}
        >
          {row.transaction_reference}
          <Badge status={row.status} />
        </Link>
      ))}
    </section>
  );
}
function Preview({
  run,
  batches,
  close,
}: {
  run: Run;
  batches: Batch[];
  close: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    dialog.current?.showModal();
  }, []);
  return (
    <dialog
      id="reportPreviewModal"
      ref={dialog}
      className="card w-full max-w-xl space-y-5"
      onClose={close}
      aria-label="Report preview"
    >
      <div className="row justify-between">
        <h2>Ledgerly · Run #{run.id}</h2>
        <button className="no-print secondary" onClick={close}>
          Close
        </button>
      </div>
      <p>{files(run, batches)}</p>
      <p>
        {date(run.created_at)} · {run.total_references} references ·{" "}
        {run.matched_count} matched
      </p>
      <Breakdown id={run.id} />
      <div className="row no-print">
        <button className="primary" onClick={() => window.print()}>
          Print
        </button>
        <Download id={run.id} />
      </div>
    </dialog>
  );
}
function Entry({
  run: r,
  batches,
  expanded,
  preview,
}: {
  run: Run;
  batches: Batch[];
  expanded: boolean;
  preview: () => void;
}) {
  const [open, set] = useState(expanded);
  const rate = r.total_references
    ? (100 * r.matched_count) / r.total_references
    : 0;
  return (
    <div className="relative flex gap-3 sm:gap-4">
      <div className="hidden sm:block w-24 pt-3 text-right text-xs font-bold">
        {date(r.created_at)}
      </div>
      <div className="flex flex-col items-center pt-3.5">
        <span className="h-3.5 w-3.5 rounded-full border-2 bg-[var(--accent)]" />
        <span className="mt-1 w-0.5 flex-1 bg-[var(--border-card)]" />
      </div>
      <div className="theme-card-subtle min-w-0 flex-1 rounded-2xl p-4 mb-4">
        <button
          aria-expanded={open}
          className="row w-full justify-between text-left"
          onClick={() => set(!open)}
        >
          <b className="font-display text-sm">Run #{r.id}</b>
          <span className="text-xs muted sm:hidden">{date(r.created_at)}</span>
          <span className="text-xs muted">{files(r, batches)}</span>
          {!open && <b className="text-xs">{r.matched_count} matched</b>}
          <span className={open ? "rotate-180" : ""}>
            <Icon name="arrow" />
          </span>
        </button>
        <div
          className={"accordion-content " + (open ? "open" : "")}
          inert={!open}
        >
          <div className="accordion-inner">
            <div className="space-y-3 mt-4">
              <div className="flex h-10 rounded-xl overflow-hidden">
                <div
                  className="good flex items-center justify-center text-xs font-bold"
                  style={{ width: rate + "%" }}
                >
                  {rate >= 30 && <span>{r.matched_count} matched</span>}
                </div>
                <div className="warn flex flex-1 items-center justify-center text-xs font-bold">
                  {rate <= 70 && (
                    <span>
                      {r.discrepancy_count}{" "}
                      {r.discrepancy_count === 1 ? "exception" : "exceptions"}
                    </span>
                  )}
                </div>
              </div>
              <div className="row justify-between text-xs font-bold">
                <span>
                  {r.matched_count} matched ({percent(rate)})
                </span>
                <span>
                  {r.discrepancy_count}{" "}
                  {r.discrepancy_count === 1 ? "discrepancy" : "discrepancies"}
                </span>
              </div>
              <div className="row">
                <Link className="primary" to={"/investigation?run=" + r.id}>
                  Review →
                </Link>
                <Download id={r.id} />
                <button className="secondary" onClick={preview}>
                  Preview
                </button>
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
const iso = (d: Date) => d.toISOString().slice(0, 10);
function weekOf(value: string) {
  const d = new Date(value);
  d.setUTCDate(d.getUTCDate() - ((d.getUTCDay() + 6) % 7));
  return iso(d);
}
export function Reports({ write }: { write: boolean }) {
  const [params] = useSearchParams();
  const query = params.get("q")?.toLowerCase() || "";
  const q = useData(load);
  const [tab, switchTab] = useState("History");
  const [week, change] = useState("");
  const [day, setDay] = useState("");
  const [preview, show] = useState<Run>();
  if (!q.data) return <State {...q} />;
  const { runs, batches, days } = q.data;
  const filtered = runs.filter((r) =>
    ("run #" + r.id + " " + files(r, batches)).toLowerCase().includes(query),
  );
  const target =
    filtered.find((r) => r.id === Number(params.get("run"))) || filtered[0];
  const monday = week || weekOf(target?.created_at || new Date().toISOString());
  const dates = Array.from({ length: 7 }, (_, i) =>
    iso(new Date(Date.parse(monday) + 86400000 * i)),
  );
  const visible = filtered.filter(
    (r) =>
      tab !== "History" ||
      (day ? [day] : dates).includes(iso(new Date(r.created_at))),
  );
  const matched = visible.reduce((s, r) => s + r.matched_count, 0),
    exceptions = visible.reduce((s, r) => s + r.discrepancy_count, 0);
  const first = visible.find((r) => r === target) ?? visible[0];
  return (
    <>
      <Heading
        label="RECONCILIATION"
        title="Reconciliation History"
        description="Track, review, and manage your reconciliation runs and downloadable reports"
      >
        <div className="row">
          <div className="theme-card inline-flex rounded-full p-1">
            {["History", "Imports", "Reports"].map((t) => (
              <button
                key={t}
                aria-pressed={t === tab}
                className={
                  "rounded-full px-4 py-1.5 text-sm font-semibold transition " +
                  (t === tab ? "theme-btn-primary" : "")
                }
                onClick={() => switchTab(t)}
              >
                {t}
              </button>
            ))}
          </div>
          {write && <NewRun />}
        </div>
      </Heading>
      {query && (
        <p>
          Results for “{query}” ·{" "}
          <Link className="accent" to="/reports">
            Clear search
          </Link>
        </p>
      )}
      {tab === "Imports" ? (
        <section className="card overflow-auto">
          <h2>Imported batches</h2>
          {batches
            .filter((b) => b.filename.toLowerCase().includes(query))
            .map((b) => (
              <div
                className="row justify-between py-4 border-b text-xs"
                key={b.id}
              >
                <strong>
                  #{b.id} · {b.filename}
                </strong>
                {b.transaction_count} transactions
                <span>{b.created_at && date(b.created_at)}</span>
              </div>
            ))}
          {!batches.some((b) => b.filename.toLowerCase().includes(query)) && (
            <p>No matching imports.</p>
          )}
        </section>
      ) : (
        <div className="grid gap-6 lg:grid-cols-12">
          <div className="space-y-6 lg:col-span-8">
            <div className="grid gap-4 sm:grid-cols-3">
              {(["runs", "matched", "exceptions"] as const).map((name, i) => (
                <div
                  key={name}
                  className="theme-card flex items-center gap-4 rounded-2xl p-5"
                >
                  <div className={"icon " + ["", "good", "warn"][i]}>
                    <Icon name={name} />
                  </div>
                  <div>
                    <div className="font-display text-2xl font-extrabold">
                      {[visible.length, matched, exceptions][i]}
                    </div>
                    <p className="text-xs muted">Total {label(name)}</p>
                  </div>
                </div>
              ))}
            </div>
            <section className="card">
              <div className="row justify-between mb-5">
                <div className="row">
                  <div className="icon">
                    <Icon name="history" />
                  </div>
                  <div>
                    <h2>{tab === "History" ? "Run History" : "Run Reports"}</h2>
                    <p className="muted text-xs">
                      {tab === "History"
                        ? "Week of " + monday + " · UTC"
                        : "All dates"}
                    </p>
                  </div>
                </div>
                {tab === "History" && (
                  <select
                    className="field"
                    aria-label="Week"
                    value={monday}
                    onChange={(e) => {
                      change(e.target.value);
                      setDay("");
                    }}
                  >
                    {[
                      ...new Set([
                        monday,
                        ...filtered.map((r) => weekOf(r.created_at)),
                      ]),
                    ]
                      .sort()
                      .reverse()
                      .map((w) => (
                        <option key={w} value={w}>
                          Week of {w}
                        </option>
                      ))}
                  </select>
                )}
              </div>
              {tab === "History" && (
                <div className="mb-6 grid grid-cols-4 gap-2 sm:grid-cols-7">
                  {dates.map((d) => (
                    <button
                      key={d}
                      aria-pressed={day === d}
                      onClick={() => setDay(day === d ? "" : d)}
                      className={
                        "relative flex flex-col items-start rounded-xl px-3 py-2.5 text-left transition " +
                        (day === d
                          ? "theme-btn-primary shadow-sm"
                          : "theme-card-subtle")
                      }
                    >
                      <b className="text-xs">
                        {new Date(d).toLocaleDateString("en", {
                          weekday: "short",
                          timeZone: "UTC",
                        })}
                      </b>
                      <span className="text-[11px]">{d.slice(5)}</span>
                      {filtered.some(
                        (r) => iso(new Date(r.created_at)) === d,
                      ) && (
                        <span
                          className="absolute top-2 right-1 h-2 w-2 rounded-full"
                          style={{
                            background:
                              day === d
                                ? "var(--accent-text)"
                                : "var(--accent)",
                          }}
                        />
                      )}
                    </button>
                  ))}
                </div>
              )}
              {!first && <p>No runs for this selection.</p>}
              {visible.map((r) => (
                <Entry
                  run={r}
                  batches={batches}
                  expanded={r === first || tab === "Reports"}
                  preview={() => show(r)}
                  key={tab + r.id}
                />
              ))}
            </section>
          </div>
          <div className="space-y-6 lg:col-span-4">
            <section className="card">
              <h2>Match Summary</h2>
              <Ring
                center={
                  matched + exceptions
                    ? percent((100 * matched) / (matched + exceptions))
                    : "—"
                }
                caption="Match Rate"
                parts={[
                  ["Exceptions", exceptions],
                  ["Matched", matched],
                ]}
              />
            </section>
            <section className="card">
              <h2>Run Trend</h2>
              <span className="muted text-xs">All runs · UTC</span>
              <Trend
                key={monday}
                compact
                days={days.filter(
                  (d) => tab === "Reports" || dates.includes(d.day),
                )}
              />
            </section>
            {first && <Recent id={first.id} />}
          </div>
        </div>
      )}
      {preview && (
        <Preview
          run={preview}
          batches={batches}
          close={() => show(undefined)}
        />
      )}
    </>
  );
}
