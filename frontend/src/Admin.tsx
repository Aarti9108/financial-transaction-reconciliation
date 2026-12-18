import { useCallback, useState, useRef } from "react";
import { FieldError, api, type User, type Role } from "./api";
import { Heading, date, Action, State, useData } from "./ui";
export function Admin({ current }: { current: User }) {
  const [search, find] = useState("");
  const [role, chooseRole] = useState("");
  const [active, chooseActive] = useState("");
  const [skip, page] = useState(0);
  const directory = useData(
    useCallback(
      () => api.users(search, role, active, skip),
      [search, role, active, skip],
    ),
  );
  const users = directory.data?.items ?? [];
  const [notice, notify] = useState("");
  const [fields, setFields] = useState<Record<string, string>>({});
  const [error, fail] = useState("");
  const [busy, pending] = useState(false);
  const [id, change] = useState("");

  const dialog = useRef<HTMLDialogElement>(null);
  function record(user: User) {
    notify(user.email + " · " + (user.is_active ? "Active" : "Inactive"));
    if (users.length === 1 && skip && active) page(skip - 20);
    directory.retry();
  }
  return (
    <>
      <Heading
        label="ADMINISTRATION"
        title="User & Role Management"
        description="Create accounts and manage team access."
      >
        <button
          className="primary rounded-full"
          onClick={() => dialog.current?.showModal()}
        >
          + Create User
        </button>
      </Heading>
      <section className="card overflow-auto">
        <h2>User directory</h2>
        <div className="row my-3">
          <input
            type="search"
            aria-label="Search users"
            placeholder="Email or user ID"
            className="field"
            maxLength={254}
            value={search}
            onChange={(e) => {
              find(e.target.value);
              page(0);
            }}
          />
          <select
            aria-label="Filter role"
            className="field"
            value={role}
            onChange={(e) => {
              chooseRole(e.target.value);
              page(0);
            }}
          >
            <option value="">All roles</option>
            <option>ADMIN</option>
            <option>ANALYST</option>
            <option>VIEWER</option>
          </select>
          <select
            aria-label="Filter access"
            className="field"
            value={active}
            onChange={(e) => {
              chooseActive(e.target.value);
              page(0);
            }}
          >
            <option value="">All accounts</option>
            <option value="true">Active</option>
            <option value="false">Inactive</option>
          </select>
        </div>
        {notice && (
          <p role="status" className="text-xs">
            {notice}
          </p>
        )}
        {!directory.data ? (
          <State {...directory} />
        ) : (
          !users.length && <p>No matching accounts.</p>
        )}
        <table className="accounts">
          <thead>
            <tr>
              {["User", "ID", "Role", "Created", "Status", "Actions"].map(
                (x) => (
                  <th key={x}>{x}</th>
                ),
              )}
            </tr>
          </thead>
          <tbody>
            {users.map((u) => (
              <tr key={u.id}>
                <td>{u.email}</td>
                <td>{u.id}</td>
                <td>{u.role}</td>
                <td>{date(u.created_at)}</td>
                <td>
                  <span className={"badge " + (u.is_active ? "good" : "warn")}>
                    {u.is_active ? "Active" : "Inactive"}
                  </span>
                </td>
                <td>
                  {u.id === current.id ? (
                    "You"
                  ) : (
                    <Action
                      run={async () => {
                        if (
                          window.confirm(
                            (u.is_active ? "Deactivate " : "Activate ") +
                              u.email +
                              " (#" +
                              u.id +
                              ")?",
                          )
                        )
                          record(await api.active(u.id, !u.is_active));
                      }}
                    >
                      {u.is_active ? "Deactivate" : "Activate"}
                    </Action>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {directory.data && (
          <div className="row mt-3 text-xs">
            <span>{directory.data.total} users</span>
            <button
              className="secondary"
              disabled={!skip}
              onClick={() => page(skip - 20)}
            >
              Previous
            </button>
            <button
              className="secondary"
              disabled={skip + 20 >= directory.data.total}
              onClick={() => page(skip + 20)}
            >
              Next
            </button>
          </div>
        )}
      </section>
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <section className="card overflow-auto">
          <h2>Role Permissions Matrix</h2>
          <table>
            <thead>
              <tr>
                <th>Capability</th>
                <th>Admin</th>
                <th>Analyst</th>
                <th>Viewer</th>
              </tr>
            </thead>
            <tbody>
              {[
                "Run Reconciliations",
                "Investigate Discrepancies",
                "Export Reports",
                "Manage Users",
              ].map((name, i) => (
                <tr key={name}>
                  <td>{name}</td>
                  <td>✓</td>
                  <td>{i === 3 ? "—" : "✓"}</td>
                  <td>{i === 1 || i === 2 ? "✓" : "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
        <section className="card space-y-4">
          <h2>Manage by user ID</h2>
          <label className="block text-sm">
            Existing user ID
            <input
              className="field block mt-2"
              type="number"
              min="1"
              value={id}
              onChange={(e) => change(e.target.value)}
            />
          </label>
          <button
            className="secondary"
            disabled={!Number.isSafeInteger(Number(id)) || Number(id) < 1}
            onClick={() => {
              find(id);
              chooseActive("");
              chooseRole("");
              page(0);
              document
                .querySelector(".accounts")
                ?.scrollIntoView({ block: "center" });
            }}
          >
            Find account
          </button>
        </section>
      </div>
      <dialog
        ref={dialog}
        className="card w-full max-w-md"
        aria-label="Create user"
        onCancel={(e) => {
          if (busy) e.preventDefault();
        }}
        onClose={() => {
          dialog.current?.querySelector("form")?.reset();
          fail("");
          setFields({});
        }}
      >
        <form
          className="space-y-4"
          onSubmit={async (e) => {
            e.preventDefault();
            const form = e.currentTarget,
              data = new FormData(form);
            pending(true);
            fail("");
            setFields({});
            try {
              if (!String(data.get("password")).trim())
                throw Error("Password must include a non-space character.");
              record(
                await api.create(
                  String(data.get("email")).trim(),
                  String(data.get("password")),
                  data.get("role") as Role,
                ),
              );
              find("");
              chooseRole("");
              chooseActive("");
              page(0);
              form.reset();
              dialog.current?.close();
            } catch (err) {
              if (err instanceof FieldError) {
                setFields(
                  Object.fromEntries(
                    err.issues.map((i) => [i.field, i.message]),
                  ),
                );
                const field = form.elements.namedItem(err.issues[0].field);
                if (field instanceof HTMLElement) field.focus();
                if (!field) fail(err.message);
              } else fail((err as Error).message);
            } finally {
              pending(false);
            }
          }}
        >
          <h2>Create User</h2>
          <label className="block">
            Email
            <input
              className="field w-full"
              name="email"
              aria-invalid={!!fields.email}
              aria-describedby={fields.email ? "email-error" : undefined}
              type="email"
              required
            />
            {fields.email && (
              <span className="block" role="alert" id="email-error">
                {fields.email}
              </span>
            )}
          </label>
          <label className="block">
            Password (15–256 characters)
            <input
              className="field w-full"
              type="password"
              name="password"
              aria-invalid={!!fields.password}
              aria-describedby={fields.password ? "password-error" : undefined}
              minLength={15}
              maxLength={256}
              autoComplete="new-password"
              required
            />
            {fields.password && (
              <span className="block" role="alert" id="password-error">
                {fields.password}
              </span>
            )}
          </label>
          <label className="block">
            Role
            <select className="field w-full" name="role">
              <option>VIEWER</option>
              <option>ANALYST</option>
              <option>ADMIN</option>
            </select>
          </label>
          {fields.role && <span role="alert">{fields.role}</span>}
          {error && <p role="alert">{error}</p>}
          <div className="row">
            <button className="primary" disabled={busy}>
              Create User
            </button>
            <button
              type="button"
              className="secondary"
              disabled={busy}
              onClick={() => {
                dialog.current?.querySelector("form")?.reset();
                dialog.current?.close();
              }}
            >
              Cancel
            </button>
          </div>
        </form>
      </dialog>
    </>
  );
}
