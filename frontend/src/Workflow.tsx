import { useEffect, useState, useCallback, useRef } from "react";
import { Link, Navigate, useSearchParams } from "react-router-dom";
import {
  api,
  statuses,
  validateCsv,
  type Batch,
  type Run,
  type Snapshot,
  type Status,
} from "./api";
import {
  Action,
  Heading,
  useData,
  State,
  Badge,
  Download,
  money,
  label,
  date,
} from "./ui";
import { Icon } from "./Icons";

function Source({
  side,
  batches,
  value,
  select,
  added,
  locked,
  lock,
}: {
  lock: (busy: boolean) => void;
  side: "A" | "B";
  batches: Batch[];
  value: number;
  select: (n: number) => void;
  added: (batch: Batch) => void;
  locked: boolean;
}) {
  const [file, choose] = useState<File>();
  const [error, fail] = useState("");
  const [over, drag] = useState(false);
  const picker = useRef<HTMLInputElement>(null);
  function pick(f?: File) {
    if (!f || locked) return;
    fail("");
    select(0);
    choose(undefined);
    try {
      validateCsv(f);
      choose(f);
    } catch (e) {
      fail((e as Error).message);
    }
  }
  const bank = side === "A";
  return (
    <section
      onDragOver={(e) => {
        e.preventDefault();
        drag(true);
      }}
      onDragLeave={() => drag(false)}
      onDrop={(e) => {
        e.preventDefault();
        drag(false);
        pick(e.dataTransfer.files[0]);
      }}
      className={
        "theme-card min-w-0 flex flex-col items-center justify-center rounded-2xl border-2 border-dashed p-8 text-center transition " +
        (over ? "dropzone-active" : "")
      }
    >
      <div className="icon mb-3">
        <Icon name={bank ? "bank" : "ledger"} />
      </div>
      <h2 className="text-sm">
        Source {side}: {bank ? "Bank Transactions" : "General Ledger Export"}{" "}
        (.csv)
      </h2>
      <p className="mt-1 text-xs muted" aria-live="polite">
        {file?.name ||
          (value
            ? "Selected batch #" + value
            : "Drag & drop a CSV file here, or click to browse")}
      </p>
      <input
        type="file"
        ref={picker}
        hidden
        accept=".csv"
        aria-label={"Source " + side + " CSV"}
        onChange={(e) => {
          pick(e.target.files?.[0]);
          e.target.value = "";
        }}
      />
      <div className="row mt-4">
        <button
          className="secondary"
          disabled={locked}
          onClick={() => picker.current?.click()}
        >
          Choose {bank ? "Bank" : "Ledger"} CSV
        </button>
        {file && (
          <Action
            key={file.name + file.lastModified}
            disabled={locked}
            className="primary"
            run={async () => {
              lock(true);
              try {
                const result = await api.upload(file);
                added({
                  id: result.batch_id,
                  filename: file.name,
                  transaction_count: result.imported_count,
                  created_at: null,
                });
                select(result.batch_id);
                choose(undefined);
              } finally {
                lock(false);
              }
            }}
          >
            Import CSV
          </Action>
        )}
      </div>
      {error && <p role="alert">{error}</p>}
      <select
        className="field mt-4 w-full"
        aria-label={"Batch " + side}
        disabled={locked}
        value={value}
        onChange={(e) => {
          choose(undefined);
          fail("");
          select(Number(e.target.value));
        }}
      >
        <option value={0}>Select imported batch</option>
        {batches.map((b) => (
          <option key={b.id} value={b.id}>
            #{b.id} · {b.filename} ({b.transaction_count})
          </option>
        ))}
      </select>
    </section>
  );
}
export function Workspace() {
  const list = useData(api.batches);
  const [extra, append] = useState<Batch[]>([]);
  const [a, setA] = useState(0),
    [b, setB] = useState(0);
  const [busy, setBusy] = useState(false);
  const [run, save] = useState<Run>();
  if (!list.data) return <State {...list} />;
  const batches = [...extra, ...list.data];
  return (
    <>
      <Heading
        label="WORKSPACE"
        title="CSV Reconciliation Workspace"
        description="Import two CSV files or select saved batches. Each import and comparison is saved immediately."
      />
      <fieldset disabled={busy} className="grid min-w-0 gap-6 lg:grid-cols-2">
        {(["A", "B"] as const).map((side) => (
          <Source
            key={side}
            side={side}
            batches={batches}
            locked={busy}
            lock={setBusy}
            value={side === "A" ? a : b}
            select={(n) => {
              save(undefined);
              (side === "A" ? setA : setB)(n);
            }}
            added={(batch) => append((prev) => [batch, ...prev])}
          />
        ))}
      </fieldset>
      <div className="theme-card flex flex-wrap items-center justify-between gap-4 rounded-2xl p-5">
        <div className="text-xs">
          <strong>Exact matching by transaction reference</strong>
          <details className="mt-2 muted">
            <summary>CSV requirements</summary>UTF-8, up to 5 MB and 10,000 data
            rows. Required headers
            <br />
            transaction_reference,source,amount,currency,status,transaction_date
            <br />
            Use INR, USD, EUR or GBP, a positive amount with up to two decimal
            places, SUCCESS, FAILED or PENDING, and an ISO date. Dates without
            an offset use UTC. Matching uses the UTC calendar day.
          </details>
        </div>
        {a !== 0 && a === b && (
          <p role="alert">Select two different batches.</p>
        )}
        <Action
          className="primary"
          disabled={busy || !a || !b || a === b}
          run={async () => {
            setBusy(true);
            try {
              save(await api.compare(a, b));
            } finally {
              setBusy(false);
            }
          }}
        >
          Run Comparison →
        </Action>
      </div>
      {run && (
        <section className="card space-y-5">
          <div className="row justify-between">
            <div>
              <h2 className="text-lg">Comparison Results · #{run.id}</h2>
              <p className="muted text-xs">
                {run.matched_count} matched · {run.discrepancy_count} exceptions
              </p>
            </div>
            <Link className="primary" to={"/investigation?run=" + run.id}>
              Investigate Discrepancies
            </Link>
            <Link className="secondary" to={"/reports?run=" + run.id}>
              View saved run
            </Link>
          </div>
          <Results key={run.id} id={run.id} />
        </section>
      )}
    </>
  );
}
export function Investigation() {
  const [params, set] = useSearchParams();
  const [start, setStart] = useState(0);
  const target = Number(params.get("run"));
  const list = useData(
    useCallback(() => api.runOptions(start, target), [start, target]),
  );
  if (!list.data) return <State {...list} />;
  const run = params.has("run")
    ? list.data.options.find((r) => r.id === Number(params.get("run")))
    : list.data.options[0];
  if (!params.has("run") && run) {
    const next = new URLSearchParams(params);
    next.set("run", String(run.id));
    return <Navigate to={"?" + next} replace />;
  }
  return (
    <>
      <Heading
        label="INVESTIGATION"
        title="Discrepancy Investigation Queue"
        description="Inspect snapshots from a saved run side by side."
      >
        <div className="row">
          {start > 0 && (
            <button className="secondary" onClick={() => setStart(start - 50)}>
              Newer runs
            </button>
          )}
          <select
            aria-label="Run"
            className="field"
            value={run?.id ?? ""}
            onChange={(e) => set({ run: e.target.value })}
          >
            {!run && <option value="">Choose a run</option>}
            {list.data.options.map((r) => (
              <option key={r.id} value={r.id}>
                Run #{r.id} · {date(r.created_at)}
              </option>
            ))}
          </select>
          {list.data.more && (
            <button className="secondary" onClick={() => setStart(start + 50)}>
              Older runs
            </button>
          )}
        </div>
      </Heading>
      {run ? (
        <Results
          key={run.id}
          id={run.id}
          investigate
          initial={Number(params.get("item")) || 0}
        />
      ) : (
        <p>
          {list.data.options.length
            ? "Select an available run."
            : "No saved runs yet."}
        </p>
      )}
    </>
  );
}
function Records({
  name,
  rows,
  status,
}: {
  name: string;
  rows: Snapshot[];
  status: Status;
}) {
  return (
    <div className="theme-card-subtle rounded-2xl p-4">
      <h3 className="mb-2.5 text-[11px] font-bold uppercase tracking-wider accent">
        {name} Record
      </h3>
      {!rows.length && <p>No record</p>}
      {rows.map((row) => (
        <dl key={row.transaction_id} className="space-y-1.5 text-xs mb-4">
          {Object.entries({
            "TXN ID": row.transaction_id,
            Source: row.source ?? "Unavailable",
            Date: row.transaction_date,
            Status: row.status,
            Amount: money(row.currency, row.amount),
          }).map(([k, v]) => (
            <div
              key={k}
              className={
                "flex justify-between gap-2 " +
                (status.startsWith(k.toUpperCase()) ||
                (k === "Amount" && status === "CURRENCY_MISMATCH")
                  ? "warn rounded-lg px-2 py-1"
                  : "")
              }
            >
              <dt>{k}</dt>
              <dd className="font-semibold text-right">{v}</dd>
            </div>
          ))}
        </dl>
      ))}
    </div>
  );
}
function Results({
  id,
  investigate = false,
  initial,
}: {
  id: number;
  investigate?: boolean;
  initial?: number;
}) {
  const [params, setParams] = useSearchParams();
  const [localFilter, setLocalFilter] = useState<Status | "">("");
  const [localSearch, setLocalSearch] = useState("");
  const [localSkip, move] = useState(0);
  const [size, more] = useState(50);
  const rawStatus = params.get("status") as Status;
  const filter = investigate
    ? statuses.includes(rawStatus) && rawStatus !== "MATCHED"
      ? rawStatus
      : ""
    : localFilter;
  const search = investigate ? (params.get("ref") ?? "") : localSearch;
  const [term, queryText] = useState(search);
  const skip = investigate
    ? Math.max(0, Number(params.get("skip")) || 0)
    : localSkip;
  const focus = investigate ? initial || 0 : 0;
  const selected = useRef<HTMLButtonElement>(null);

  function queue(
    next: { item?: number; skip?: number; status?: string; ref?: string },
    replace = false,
  ) {
    const state = new URLSearchParams({ run: String(id) });
    const ref = next.ref ?? search;
    const status = next.status ?? filter;
    if (ref) state.set("ref", ref);
    if (status) state.set("status", status);
    if (next.item) state.set("item", String(next.item));
    if (next.skip) state.set("skip", String(next.skip));
    setParams(state, { replace });
  }
  function resetLocal() {
    move(0);
    more(50);
  }
  useEffect(() => {
    const timer = setTimeout(() => queryText(search), 200);
    return () => clearTimeout(timer);
  }, [search]);
  const query = useData(
    useCallback(
      () =>
        api.results(id, {
          reference: term,
          status: filter,
          skip,
          limit: size,
          focus,
          discrepancies: investigate,
        }),
      [id, term, filter, skip, size, focus, investigate],
    ),
  );
  const page = query.data?.rows ?? [];
  const offset = query.data?.offset ?? 0;
  const total = query.data?.total ?? 0;
  const item = page.find((row) => row.id === focus) ?? page[0];
  useEffect(() => {
    if (focus && query.data)
      selected.current?.scrollIntoView?.({ block: "nearest" });
  }, [focus, query.data]);
  function changePage(start: number) {
    if (investigate) queue({ skip: start });
    else {
      more(50);
      move(start);
    }
  }
  return (
    <>
      <div className="row">
        <input
          className="field"
          placeholder="Search reference…"
          aria-label="Search reference"
          value={search}
          maxLength={100}
          onChange={(e) => {
            if (investigate) queue({ ref: e.target.value }, true);
            else {
              resetLocal();
              setLocalSearch(e.target.value);
            }
          }}
        />
        <select
          className="field"
          aria-label="Filter type"
          value={filter}
          onChange={(e) => {
            if (investigate) queue({ status: e.target.value }, true);
            else {
              resetLocal();
              setLocalFilter(e.target.value as Status | "");
            }
          }}
        >
          <option value="">All Types</option>
          {statuses.slice(investigate ? 1 : 0).map((s) => (
            <option key={s} value={s}>
              {label(s)}
            </option>
          ))}
        </select>
        <Download id={id} status={filter || undefined} />
        <span className="muted text-xs">
          Exports {filter ? label(filter) : "all run results"} regardless of
          search
        </span>
      </div>
      {!query.data || term !== search ? (
        <State {...query} />
      ) : !item ? (
        <p>No {investigate ? "discrepancies" : "results"} found.</p>
      ) : investigate ? (
        <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
          <div className="space-y-3 lg:col-span-5 max-h-[32vh] lg:max-h-[65vh] overflow-auto p-1">
            {page.map((r) => (
              <button
                className="theme-card w-full rounded-2xl text-left p-4 space-y-2 aria-pressed:border-[var(--accent)] aria-pressed:bg-[var(--accent-soft)]"
                aria-pressed={item === r}
                ref={item === r ? selected : undefined}
                onClick={() => queue({ item: r.id })}
                key={r.id}
              >
                <div className="font-display text-sm font-bold">
                  {r.transaction_reference}
                </div>
                <Badge status={r.status} />
              </button>
            ))}
          </div>
          <section aria-live="polite" className="card lg:col-span-7 self-start">
            <div className="row justify-between border-b pb-4 mb-5">
              <div>
                <span className="text-xs font-bold accent">
                  #{item.id} · Run #{id}
                </span>
                <h2 className="text-lg">{item.transaction_reference}</h2>
              </div>
              <Badge status={item.status} />
            </div>
            {item.details ? (
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 mb-5">
                <Records
                  name="Bank"
                  rows={item.details.source_a}
                  status={item.status}
                />
                <Records
                  name="Ledger"
                  rows={item.details.source_b}
                  status={item.status}
                />
              </div>
            ) : (
              <p>Snapshot unavailable.</p>
            )}
          </section>
        </div>
      ) : (
        <div className="overflow-auto">
          <table>
            <thead>
              <tr>
                <th>TXN ID</th>
                <th>Bank · Source A</th>
                <th>Ledger · Source B</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {page.map((r) => (
                <tr key={r.id}>
                  <td>
                    {r.transaction_reference}
                    {r.details?.recovered && (
                      <small className="block muted">
                        Recovered from batches
                      </small>
                    )}
                  </td>
                  {[r.details?.source_a, r.details?.source_b].map((side, i) => (
                    <td key={i}>
                      {side?.length
                        ? side.map((x) => (
                            <div key={x.transaction_id}>
                              {money(x.currency, x.amount)}
                              <small className="block muted">
                                {x.source ?? "Source unavailable"} · {x.status}{" "}
                                · {x.transaction_date}
                              </small>
                            </div>
                          ))
                        : "—"}
                    </td>
                  ))}
                  <td>
                    {r.details && r.status !== "MATCHED" ? (
                      <Link to={"/investigation?run=" + id + "&item=" + r.id}>
                        <Badge status={r.status} />
                      </Link>
                    ) : (
                      <Badge status={r.status} />
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <small>
            Recovered details come from the original batches. A dash means no
            verified record is available.
          </small>
        </div>
      )}
      {query.data && total > 0 && (
        <div className="row text-xs">
          <span>
            {offset + 1}–{offset + page.length} of {total}
          </span>
          {offset > 0 && (
            <button
              className="secondary"
              onClick={() => changePage(Math.max(0, offset - 50))}
            >
              Previous
            </button>
          )}
          {offset + page.length < total && (
            <>
              {!investigate && size < 500 && (
                <button className="secondary" onClick={() => more(size + 50)}>
                  Show more
                </button>
              )}
              <button
                className="secondary"
                onClick={() => changePage(offset + page.length)}
              >
                Next
              </button>
            </>
          )}
        </div>
      )}
      {focus && query.error && (
        <button
          className="secondary"
          onClick={() => queue({ ref: "", status: "" }, true)}
        >
          Return to queue
        </button>
      )}
    </>
  );
}
