import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { api, type Status, type Batch, type Run } from "./api";
export function useData<T>(load: () => Promise<T>) {
  const [state, set] = useState<{
    load: typeof load;
    version: number;
    data?: T;
    error?: string;
  }>();
  const [version, reload] = useState(0);
  useEffect(() => {
    let active = true;
    load().then(
      (data) => {
        if (active) set({ load, version, data });
      },
      (e) => {
        if (active) set({ load, version, error: e.message });
      },
    );
    return () => {
      active = false;
    };
  }, [load, version]);
  // Never render the previous selection while a new query is pending.
  const current =
    state?.load === load && state.version === version ? state : undefined;
  return {
    data: current?.data,
    error: current?.error,
    retry: () => reload((v) => v + 1),
  };
}
export function State({ error, retry }: { error?: string; retry: () => void }) {
  return error ? (
    <p role="alert">
      {error} <button onClick={retry}>Retry</button>
    </p>
  ) : (
    <p role="status">Loading…</p>
  );
}
export function Action({
  run,
  children,
  className = "secondary",
  disabled = false,
}: {
  run: () => Promise<unknown>;
  children: ReactNode;
  className?: string;
  disabled?: boolean;
}) {
  const [busy, set] = useState(false);
  const [error, fail] = useState("");
  return (
    <span>
      <button
        className={className}
        disabled={busy || disabled}
        onClick={async () => {
          set(true);
          fail("");
          try {
            await run();
          } catch (e) {
            fail((e as Error).message);
          } finally {
            set(false);
          }
        }}
      >
        {busy ? "Working…" : children}
      </button>
      {error && (
        <span className="block" role="alert">
          {error}
        </span>
      )}
    </span>
  );
}
export function Download({ id, status }: { id: number; status?: Status }) {
  return <Action run={() => api.download(id, status)}>Export CSV ↓</Action>;
}
export function Heading({
  label,
  title,
  description,
  children,
}: {
  label: string;
  title: string;
  description: string;
  children?: ReactNode;
}) {
  return (
    <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
      <div>
        <div className="accent text-[11px] tracking-widest font-bold">
          {label}
        </div>
        <h1 className="mt-1 font-display text-2xl font-extrabold tracking-tight sm:text-3xl">
          {title}
        </h1>
        <p className="muted mt-1 text-sm">{description}</p>
      </div>
      {children}
    </div>
  );
}
export function NewRun() {
  return (
    <Link className="primary rounded-full" to="/reconciliation">
      + New CSV Comparison
    </Link>
  );
}
export function files(run: Run, batches: Batch[]) {
  return [run.source_a_batch_id, run.source_b_batch_id]
    .map((id) => batches.find((b) => b.id === id)?.filename ?? "Batch #" + id)
    .join(" vs ");
}
export function label(value: string) {
  return value
    .toLowerCase()
    .replaceAll("_", " ")
    .replace(/\b\w/g, (s) => s.toUpperCase());
}
export function Badge({ status }: { status: Status }) {
  return (
    <span className={"badge " + (status === "MATCHED" ? "good" : "warn")}>
      {label(status)}
    </span>
  );
}
export const date = (s: string) =>
  new Date(s).toLocaleString("en-GB", {
    timeZone: "UTC",
    dateStyle: "medium",
    timeStyle: "short",
  }) + " UTC";
export const percent = (n: number) => Number(n.toFixed(2)) + "%";
export function money(currency: string, amount: string) {
  const [whole, fraction = ""] = amount.split(".");
  return (
    currency +
    " " +
    whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",") +
    "." +
    fraction.padEnd(2, "0")
  );
}
