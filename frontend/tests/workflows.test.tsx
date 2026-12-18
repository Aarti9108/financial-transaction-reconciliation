// @vitest-environment jsdom
import { afterEach, expect, it, vi } from "vitest";
import {
  cleanup,
  fireEvent,
  render,
  renderHook,
  screen,
  waitFor,
} from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { App } from "../src/App";
import { api, clearSession, renew, validateCsv, type Role } from "../src/api";
import { money, useData } from "../src/ui";

afterEach(() => {
  cleanup();
  clearSession();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  localStorage.clear();
});
const run = {
  id: 7,
  created_at: "2026-01-01T00:00:00Z",
  total_references: 1,
  matched_count: 0,
  discrepancy_count: 1,
  source_a_batch_id: 1,
  source_b_batch_id: 2,
};
const result = {
  id: 2,
  run_id: 7,
  transaction_reference: "Ref-8",
  status: "CURRENCY_MISMATCH",
  details: {
    source_a: [{ transaction_id: 1, currency: "USD", amount: "9999999999.99" }],
    source_b: [{ transaction_id: 2, currency: "INR", amount: "1.10" }],
  },
};
function mockApi(role: Role = "ANALYST") {
  const fetcher = vi.fn(async (url: string, init: RequestInit) => {
    const path = new URL(url, "http://test").pathname.replace(/^\/api/, "");
    if (path === "/auth/refresh") return Response.json({}, { status: 401 });
    if (path === "/auth/logout") return new Response(null, { status: 204 });
    if (path === "/auth/login")
      return Response.json({ access_token: "test-only", expires_in: 60 });
    if (new Headers(init.headers).get("Authorization") !== "Bearer test-only")
      return Response.json({}, { status: 401 });
    const responses: Record<string, unknown> = {
      "/auth/me": { email: "test@example.org", role, id: 1 },
      "/analytics/summary": {
        latest_run: null,
        total_transactions: 0,
        total_reconciliation_runs: 0,
        total_import_batches: 0,
      },
      "/analytics/trends": [],
      "/analytics/transactions": [],
      "/import-batches": [
        { id: 2, filename: "ledger.csv", transaction_count: 1 },
      ],
      "/transactions/import-csv": { batch_id: 1, imported_count: 1 },
      "/reconciliation-runs": init.method === "POST" ? run : [run],
      "/reconciliation-runs/7/results": [result],
    };
    return Response.json(responses[path]);
  });
  vi.stubGlobal("fetch", fetcher);
  return fetcher;
}
async function signIn(path: string) {
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
  fireEvent.change(await screen.findByLabelText("Work Email"), {
    target: { value: "test@example.org" },
  });
  fireEvent.change(screen.getByLabelText("Password"), {
    target: { value: "test" },
  });
  fireEvent.click(screen.getByText("Sign In →"));
}
it("protects writes and administration from viewers and clears login on logout", async () => {
  mockApi("VIEWER");
  await signIn("/reconciliation");
  await screen.findByText("Financial Analytics & Overview");
  expect(screen.queryByText("Admin Panel")).toBeNull();
  expect(screen.queryByText("New CSV Comparison")).toBeNull();
  expect(
    JSON.stringify(localStorage) + JSON.stringify(sessionStorage),
  ).not.toContain("test-only");
  fireEvent.click(screen.getAllByText("Sign Out")[0]);
  await screen.findByText("Sign in to Ledgerly");
  await expect(api.runs()).rejects.toThrow("Sign in");
});
it("submits multipart CSV, prevents identical batches, saves via server and opens snapshot details", async () => {
  const fetcher = mockApi();
  await signIn("/reconciliation");
  const bank = await screen.findByLabelText("Source A CSV");
  fireEvent.change(bank, {
    target: { files: [new File(["test"], "bank.csv")] },
  });
  fireEvent.click(screen.getByText("Import CSV"));
  await screen.findByText("Selected batch #1");
  expect(
    fetcher.mock.calls.find(([url]) => url.endsWith("import-csv"))?.[1].body,
  ).toBeInstanceOf(FormData);
  const select = screen.getByLabelText("Batch B");
  fireEvent.change(select, { target: { value: "1" } });
  expect(
    (screen.getByText("Run Comparison →") as HTMLButtonElement).disabled,
  ).toBe(true);
  fireEvent.change(select, { target: { value: "2" } });
  fireEvent.click(screen.getByText("Run Comparison →"));
  await screen.findByText("Ref-8");
  expect(
    fetcher.mock.calls.find(([url]) =>
      url.endsWith("/reconciliation-runs"),
    )?.[1].body,
  ).toBe(JSON.stringify({ source_a_batch_id: 1, source_b_batch_id: 2 }));
  fireEvent.click(screen.getByText("Investigate Discrepancies"));
  await screen.findByText("Bank Record");
  expect(screen.getByText("USD 9,999,999,999.99")).toBeTruthy();
  expect(screen.getByText("INR 1.10")).toBeTruthy();
});
it("expires in memory and rejects further requests", async () => {
  vi.useFakeTimers();
  mockApi();
  await api.login("test@example.org", "test");
  vi.advanceTimersByTime(60000);
  await expect(api.summary()).rejects.toThrow("Sign in");
});
it("clears credentials after a rejected authenticated request", async () => {
  const fetcher = mockApi();
  await api.login("test@example.org", "test");
  fetcher.mockResolvedValueOnce(
    Response.json({ detail: "Expired" }, { status: 401 }),
  );
  await expect(api.summary()).rejects.toThrow("Expired");
  await expect(api.summary()).rejects.toThrow("Sign in");
});
it("keeps invalid credentials out of protected screens", async () => {
  mockApi()
    .mockResolvedValueOnce(Response.json({}, { status: 401 }))
    .mockResolvedValueOnce(
      Response.json({ detail: "Denied" }, { status: 401 }),
    );
  await signIn("/admin");
  expect((await screen.findByRole("alert")).textContent).toBe("Denied");
});
it("rejects invalid uploads and formats large totals without binary rounding", () => {
  expect(() => validateCsv(new File(["bad"], "x.exe"))).toThrow();
  expect(() => validateCsv(new File([], "empty.csv"))).toThrow();
  expect(money("GBP", "999999999999999999.79")).toBe(
    "GBP 999,999,999,999,999,999.79",
  );
});
it("persists one of six themes", async () => {
  render(
    <MemoryRouter>
      <App />
    </MemoryRouter>,
  );
  fireEvent.click(screen.getByLabelText("Select color theme"));
  fireEvent.click(screen.getByLabelText("Midnight Plum"));
  await waitFor(() =>
    expect(document.documentElement.dataset.theme).toBe("midnight-plum"),
  );
  expect(localStorage.getItem("ledgerly.theme")).toBe("midnight-plum");
});

it("sends account changes only through the admin endpoints", async () => {
  const fetcher = mockApi("ADMIN");
  await api.login("test@example.org", "test");
  fetcher.mockResolvedValueOnce(
    Response.json({ id: 42, role: "VIEWER", is_active: true }),
  );
  const account = await api.create(
    "viewer@example.org",
    "a test password for validation",
    "VIEWER",
  );
  fetcher.mockResolvedValueOnce(Response.json({ id: 42, is_active: false }));
  expect((await api.active(account.id, false)).is_active).toBe(false);
  expect(fetcher.mock.calls.at(-1)).toEqual([
    expect.stringMatching(/\/users\/42\/active$/),
    expect.objectContaining({ method: "PATCH", body: '{"is_active":false}' }),
  ]);
});
it("shows invalid CSV row numbers without echoing raw inputs", async () => {
  const fetcher = mockApi();
  await api.login("test@example.org", "test");
  fetcher.mockResolvedValueOnce(
    Response.json(
      {
        detail: {
          message: "Validation failed.",
          errors: [{ row: 2, error: "private content" }],
        },
      },
      { status: 422 },
    ),
  );
  await expect(api.upload(new File(["bad"], "bad.csv"))).rejects.toThrow(
    /^Validation failed. Check rows 2\.$/,
  );
});
it("follows pagination for batch selection", async () => {
  const fetcher = mockApi();
  await api.login("test@example.org", "test");
  fetcher.mockResolvedValueOnce(
    Response.json(Array.from({ length: 500 }, (_, id) => ({ id }))),
  );
  expect(await api.batches()).toHaveLength(501);
  expect(fetcher.mock.calls.at(-1)?.[0]).toContain("skip=500");
});

it("coalesces simultaneous renewals without exposing a cookie to JavaScript", async () => {
  const f = mockApi();
  f.mockResolvedValueOnce(
    Response.json({ access_token: "test-only", expires_in: 60 }),
  );
  const users = await Promise.all([renew(), renew(), renew()]);
  expect(users.every((u) => u.id === 1)).toBe(true);
  const requests = f.mock.calls.filter(([url]) =>
    url.endsWith("/auth/refresh"),
  );
  expect(requests).toHaveLength(1);
  expect(requests[0][1].credentials).toBe("include");
  expect(new Headers(requests[0][1].headers).get("X-Ledgerly")).toBe("1");
});
it("restores a protected route from the refresh cookie", async () => {
  mockApi().mockResolvedValueOnce(
    Response.json({ access_token: "test-only", expires_in: 60 }),
  );
  render(
    <MemoryRouter initialEntries={["/reconciliation"]}>
      <App />
    </MemoryRouter>,
  );
  await screen.findByText("CSV Reconciliation Workspace");
  expect(
    JSON.stringify(localStorage) + JSON.stringify(sessionStorage),
  ).not.toContain("test-only");
});

it("does not display the previous results when a new filter is loading", async () => {
  const first = async () => ["previous"];
  let resolve!: (value: string[]) => void;
  const next = () =>
    new Promise<string[]>((done) => {
      resolve = done;
    });
  const { result, rerender } = renderHook((load) => useData<string[]>(load), {
    initialProps: first,
  });
  await waitFor(() => expect(result.current.data).toEqual(["previous"]));
  rerender(next);
  expect(result.current.data).toBeUndefined();
  resolve(["filtered"]);
  await waitFor(() => expect(result.current.data).toEqual(["filtered"]));
});
