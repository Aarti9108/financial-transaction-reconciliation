export type Role = "ADMIN" | "ANALYST" | "VIEWER";
export interface User {
  id: number;
  email: string;
  role: Role;
  is_active: boolean;
  created_at: string;
}
export interface Batch {
  id: number;
  filename: string;
  transaction_count: number;
  created_at: string | null;
}
export interface Run {
  id: number;
  source_a_batch_id: number;
  source_b_batch_id: number;
  total_references: number;
  matched_count: number;
  discrepancy_count: number;
  created_at: string;
}
interface Rates {
  match_rate: number;
  discrepancy_rate: number;
}
export interface Summary extends Rates {
  total_transactions: number;
  total_import_batches: number;
  total_reconciliation_runs: number;
  latest_run: Run | null;
}
export interface Day extends Rates {
  day: string;
  run_count: number;
  reference_checks: number;
  matched_count: number;
  discrepancy_count: number;
}
export interface Group {
  currency: string;
  source: string;
  status: string;
  transaction_count: number;
  total_amount: string;
}
export const statuses = [
  "MATCHED",
  "AMOUNT_MISMATCH",
  "CURRENCY_MISMATCH",
  "MISSING_IN_SOURCE_A",
  "MISSING_IN_SOURCE_B",
  "DATE_MISMATCH",
  "STATUS_MISMATCH",
  "DUPLICATE_TRANSACTION",
] as const;
export type Status = (typeof statuses)[number];
export interface Stats extends Rates {
  run_id: number;
  matched_count: number;
  unmatched_count: number;
  discrepancy_distribution: Record<Status, number>;
}
export interface Snapshot {
  source?: string;
  transaction_id: number;
  amount: string;
  currency: string;
  status: string;
  transaction_date: string;
}
export interface Result {
  id: number;
  run_id: number;
  transaction_reference: string;
  status: Status;
  details: {
    recovered?: boolean;
    source_a: Snapshot[];
    source_b: Snapshot[];
  } | null;
}

const base = import.meta.env.PROD
  ? "/api"
  : (import.meta.env.VITE_API_URL || "http://localhost:8000").replace(/\/$/, "");
let token = "";
let deadline = 0;
let timer: number | undefined;
let controller = new AbortController();
let pending: Promise<User> | undefined;
let identity: User | undefined;
export class FieldError extends Error {
  constructor(
    message: string,
    readonly issues: { field: string; message: string }[],
  ) {
    super(message);
  }
}
export function clearSession() {
  window.clearTimeout(timer);
  controller.abort();
  controller = new AbortController();
  pending = undefined;
  identity = undefined;
  token = "";
  deadline = 0;
}
function expire() {
  clearSession();
  window.dispatchEvent(new Event("expired"));
}
type Grant = { access_token: string; expires_in: number };
async function accept(grant: Grant, signal: AbortSignal) {
  signal.throwIfAborted();
  if (!grant.access_token || !(grant.expires_in > 0))
    throw Error("Sign in again.");
  const response = await fetch(base + "/auth/me", {
    headers: new Headers({ Authorization: "Bearer " + grant.access_token }),
    signal,
    cache: "no-store",
    redirect: "error",
  });
  if (!response.ok) throw Error("Sign in again.");
  const user: User = await response.json();
  signal.throwIfAborted();
  if (identity && (user.id !== identity.id || user.role !== identity.role))
    throw Error("Account changed. Sign in again.");
  identity = user;
  token = grant.access_token;
  deadline = Date.now() + grant.expires_in * 1000;
  window.clearTimeout(timer);
  timer = window.setTimeout(checkExpiry, grant.expires_in * 1000);
  return user;
}
async function serialize<T>(fn: () => Promise<T>): Promise<T> {
  return navigator.locks
    ? navigator.locks.request("ledgerly-session", fn)
    : fn();
}
export function renew(): Promise<User> {
  if (pending) return pending;
  const signal = controller.signal;
  pending = serialize(async () => {
    signal.throwIfAborted();
    for (let i = 0; i < 3; i++) {
      const r = await fetch(base + "/auth/refresh", {
        method: "POST",
        headers: new Headers({ "X-Ledgerly": "1" }),
        credentials: "include",
        signal,
        cache: "no-store",
        redirect: "error",
      });
      if (r.status === 409) {
        await new Promise((resolve) => setTimeout(resolve, 100 * (i + 1)));
        continue;
      }
      if (!r.ok) throw Error("Sign in again.");
      return accept(await r.json(), signal);
    }
    throw Error("Sign in again.");
  })
    .catch((e) => {
      if (!signal.aborted) {
        if (identity) expire();
        else clearSession();
      }
      throw e;
    })
    .finally(() => {
      if (!signal.aborted) pending = undefined;
    });
  return pending;
}
export function checkExpiry() {
  if (token && Date.now() >= deadline) void renew().catch(() => {});
}
async function request(
  path: string,
  body?: object,
  method = body ? "POST" : "GET",
  retry = true,
): Promise<Response> {
  const login = path === "/auth/login";
  if (!login) {
    if (pending || (token && Date.now() >= deadline))
      await renew().catch(() => {
        throw Error("Sign in again.");
      });
    if (!token) throw Error("Sign in to continue.");
  }
  const used = token;
  const headers = new Headers();
  if (login) headers.set("X-Ledgerly", "1");
  if (!login) headers.set("Authorization", "Bearer " + token);
  if (body && !(body instanceof FormData))
    headers.set("Content-Type", "application/json");
  const signal = controller.signal;
  const res = await fetch(base + path, {
    method,
    credentials: login ? "include" : "omit",
    headers,
    signal,
    cache: "no-store",
    redirect: "error",
    body: body instanceof FormData ? body : JSON.stringify(body),
  }).catch(() => {
    throw Error("Cannot reach the API. Check the connection before retrying.");
  });
  signal.throwIfAborted();
  if (!res.ok) {
    if (!login && res.status === 401) {
      if (retry) {
        if (token === used) await renew().catch(() => {});
        if (!signal.aborted && token) return request(path, body, method, false);
      }
      if (!signal.aborted && token === used) expire();
    }
    const payload = await res.json().catch(() => null);
    const detail = payload?.detail;
    if (path === "/users" && typeof detail === "string") {
      if (res.status === 409)
        throw new FieldError(detail, [{ field: "email", message: detail }]);
      if (payload.issues?.length) throw new FieldError(detail, payload.issues);
    }
    if (typeof detail?.message === "string") {
      const issues = detail.errors
        ?.slice(0, 3)
        .flatMap(
          (e: { row: number; issues?: { field: string; message: string }[] }) =>
            e.issues?.map(
              (i) => "Row " + e.row + " · " + i.field + " — " + i.message,
            ) ?? [],
        );
      if (issues?.length) throw Error(detail.message + " " + issues.join(" "));
      const rows = Array.isArray(detail.errors)
        ? detail.errors.slice(0, 3).map((e: { row: number }) => e.row)
        : [];
      throw Error(
        detail.message +
          (rows.length ? " Check rows " + rows.join(", ") + "." : "") +
          (Array.isArray(detail.required_columns)
            ? " Required columns: " + detail.required_columns.join(", ")
            : ""),
      );
    }
    throw Error(
      typeof detail === "string"
        ? detail
        : res.status === 422
          ? "Check the submitted fields."
          : "Request failed (" + res.status + ").",
    );
  }
  return res;
}
async function json<T>(
  path: string,
  body?: object,
  method?: string,
): Promise<T> {
  const response = await request(path, body, method);
  return response.json();
}
async function pages<T>(path: string) {
  const rows: T[] = [];
  for (let skip = 0; ; skip += 500) {
    const page = await json<T[]>(
      path + (path.includes("?") ? "&" : "?") + "limit=500&skip=" + skip,
    );
    rows.push(...page);
    if (page.length < 500) return rows;
  }
}
export function validateCsv(file: File) {
  if (!/\.csv$/i.test(file.name) || !file.size)
    throw Error("Choose a non-empty CSV file.");
  if (file.size > 5 * 1024 * 1024)
    throw Error("Files must be 5 MB or smaller.");
}
export const api = {
  async login(email: string, password: string) {
    clearSession();
    const signal = controller.signal;
    return serialize(async () => {
      const grant = await json<Grant>("/auth/login", { email, password });
      return accept(grant, signal);
    });
  },
  async logout() {
    return serialize(async () => {
      const r = await fetch(base + "/auth/logout", {
        method: "POST",
        headers: new Headers({ "X-Ledgerly": "1" }),
        credentials: "include",
        cache: "no-store",
        redirect: "error",
      });
      if (!r.ok && r.status !== 401) throw Error("Logout failed");
      clearSession();
    });
  },
  users: (q: string, role: string, active: string, skip: number) =>
    json<{ items: User[]; total: number }>(
      "/users?" +
        new URLSearchParams({
          q,
          skip: String(skip),
          limit: "20",
          ...(role ? { role } : {}),
          ...(active ? { active } : {}),
        }),
    ),
  summary: () => json<Summary>("/analytics/summary"),
  trends: () => pages<Day>("/analytics/trends"),
  totals: () => pages<Group>("/analytics/transactions"),
  stats: (id: number) => json<Stats>("/analytics/runs/" + id),
  runOptions: async (skip: number, target: number) => {
    const options = await json<Run[]>(
      "/reconciliation-runs?skip=" + skip + "&limit=51",
    );
    const more = options.length > 50;
    if (more) options.pop();
    if (target > 0 && !options.some((r) => r.id === target)) {
      try {
        options.unshift(await json<Run>("/reconciliation-runs/" + target));
      } catch {
        throw Error("Could not load the selected run.");
      }
    }
    return { options, more };
  },
  runs: () => pages<Run>("/reconciliation-runs"),
  batches: () => pages<Batch>("/import-batches"),
  async results(
    id: number,
    {
      skip = 0,
      limit = 50,
      reference = "",
      status = "",
      discrepancies = false,
      focus = 0,
    } = {},
  ) {
    const params = new URLSearchParams({
      skip: String(skip),
      limit: String(limit),
      detailed: "true",
      discrepancies: String(discrepancies),
      reference,
    });
    if (status) params.set("status", status);
    if (focus) params.set("focus_id", String(focus));
    const response = await request(
      "/reconciliation-runs/" + id + "/results?" + params,
    );
    const rows: Result[] = await response.json();
    return {
      rows,
      offset: Number(response.headers.get("X-Page-Offset") ?? skip),
      total: Number(response.headers.get("X-Total-Count") ?? rows.length),
    };
  },
  upload(file: File) {
    validateCsv(file);
    const form = new FormData();
    form.set("file", file);
    return json<{ batch_id: number; imported_count: number }>(
      "/transactions/import-csv",
      form,
    );
  },
  compare(a: number, b: number) {
    if (!a || !b || a === b) throw Error("Select two different batches.");
    return json<Run>("/reconciliation-runs", {
      source_a_batch_id: a,
      source_b_batch_id: b,
    });
  },
  async download(id: number, status?: Status) {
    const res = await request(
      "/reconciliation-runs/" +
        id +
        "/export?layout=analyst" +
        (status ? "&status=" + status : ""),
    );
    if (!res.headers.get("Content-Type")?.includes("text/csv"))
      throw Error("CSV unavailable.");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(await res.blob());
    a.download = "run-" + id + (status ? "-" + status : "") + ".csv";
    a.click();
    window.setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  },
  create: (email: string, password: string, role: Role) =>
    json<User>("/users", { email, password, role }),
  active: (id: number, is_active: boolean) =>
    json<User>("/users/" + id + "/active", { is_active }, "PATCH"),
};
