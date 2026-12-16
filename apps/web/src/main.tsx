import { useState, useEffect } from "react";
import { createRoot } from "react-dom/client";
import {
  Users,
  Building2,
  ShieldCheck,
  History,
  LayoutDashboard,
  LogOut,
  ArrowUpDown,
  Plus,
  Menu,
} from "lucide-react";
import "./style.css";
import { Masters, Detail } from "./Masters";
import { Installation, installNav } from "./Installation";
import { displayDate } from "./WorkflowTracker";
import { Core, coreNav } from "./Core";
import { SharedReferences } from "./SharedReferences";
import { RM, rmNav } from "./RM";
import { Sales, salesNav } from "./Sales";
type Item = {
  position: number;
  department_id: number;
  active: boolean;
  mobile: string;
  address: string;
  birth_date: string;
  joining_date: string;
  own_branch: boolean;
  at: string;
  action: string;
  actor_label?: string;
  target: string;
  id: number;
  name: string;
  first_name: string;
  last_name: string;
  email: string;
  username: string;
  branch: string;
  department: number;
  designation: string;
  role: number;
  manager: number;
  status: string;
  is_active: boolean;
  global_scope: boolean;
  locked: boolean;
  grants: string[];
};
type Home = {
  summary?: Record<string, string>;
  final_review: boolean;
  section1: boolean;
  s1_fixture: boolean;
  install_review: boolean;
  install_fixture: boolean;
  rm_review: boolean;
  browser_fixture: boolean;
  sales_review: boolean;
  review: boolean;
  branches: Item[];
  positions: Item[];
  masters: string[];
  me: Item;
  title: string;
  grants: string[];
  actions: string[];
  departments: Item[];
  roles: Item[];
  managers: Item[];
  total: number;
  active: number;
  teams: { department__name: string; total: number }[];
  global_scope: boolean;
};
const cloud = import.meta.env.VITE_CLOUD_REVIEW === "1";
let csrf = "";
function signOut() {
  location.replace("/?signedout=" + Date.now());
}
export async function api<T>(
  path: string,
  body?: object,
  method = "POST",
): Promise<T> {
  const res = await fetch(
    "/api/v1/" + path,
    body
      ? {
          method,
          headers:
            body instanceof FormData
              ? { "X-CSRFToken": csrf }
              : { "Content-Type": "application/json", "X-CSRFToken": csrf },
          body: body instanceof FormData ? body : JSON.stringify(body),
        }
      : {},
  );
  const data = await res
    .json()
    .catch(() => ({ detail: "Request failed. Refresh and try again." }));
  if (!res.ok) {
    if (
      res.status === 403 &&
      !path.startsWith("auth") &&
      !(await api<{ authenticated: boolean }>("auth/state")).authenticated
    )
      signOut();
    throw Error(
      Array.isArray(data)
        ? data.join(" ")
        : Object.entries(data)
            .map(([k, v]) => k + " · " + v)
            .join(" "),
    );
  }
  if (data.csrf) csrf = data.csrf;
  return data;
}
const nav = {
  home: LayoutDashboard,
  employees: Users,
  departments: Building2,
  roles: ShieldCheck,
  audit: History,
};
const statuses = ["Employed", "Suspended", "Left"];
const logo = (
  <strong className="flex items-center gap-3 text-xl tracking-widest">
    <ArrowUpDown
      className="rounded-lg bg-blue-600 p-1.5 text-white"
      size={34}
    />
    LIFTON
  </strong>
);
function App() {
  const [home, setHome] = useState<Home>(),
    [ready, setReady] = useState(false),
    [hash, setHash] = useState(location.hash),
    [err, error] = useState(""),
    [list, setList] = useState<{ rows: Item[]; count: number }>(),
    [editing, edit] = useState<Partial<Item>>(),
    [q, search] = useState(""),
    [department, dept] = useState(""),
    [status, filter] = useState(""),
    [page, paginate] = useState(1),
    [menu, toggle] = useState(false),
    [busy, lock] = useState(false);
  const [section, uid, token] = hash.slice(1).split("/");
  const master = home?.masters?.includes(section);
  const [detail, view] = useState(0),
    [dep, setDep] = useState(0);
  const can = (a: string) => home?.grants.includes(a);
  const core = (a: string) =>
    home?.section1 &&
    Object.hasOwn(coreNav, a) &&
    can(a + (a === "leave" ? ".apply" : ".view"));
  const shared = can("shared.references") && section === "references";
  const install =
    can("install.view") &&
    Object.hasOwn(installNav, section) &&
    (section !== "install-reports" || can("install.report"));
  const rm =
    can("rm.view") &&
    Object.hasOwn(rmNav, section) &&
    (section !== "rm-reports" || can("rm.report"));
  const sales = can("sales.view") && Object.hasOwn(salesNav, section);
  const visible = (key: string) =>
    key === "home" ||
    (can(key + ".view") && (key === "employees" || home?.global_scope));
  const k =
    home && Object.keys(nav).includes(section) && visible(section)
      ? section
      : "home";
  const employee = k === "employees",
    role = k === "roles";
  const refresh = async () => setHome(await api<Home>("home"));
  useEffect(() => {
    const route = () => {
      setHash(location.hash);
      if (location.hash === "#home")
        void refresh().catch((e) => error(e.message));
      edit(undefined);
      view(0);
      toggle(false);
      error("");
      paginate(1);
      search("");
      dept("");
      filter("");
      setList(undefined);
    };
    window.addEventListener("hashchange", route);
    api<{ authenticated: boolean }>("auth/state")
      .then(async (s) => {
        if (s.authenticated && section !== "reset") await refresh();
      })
      .catch((e) => error(e.message))
      .finally(() => setReady(true));
    return () => window.removeEventListener("hashchange", route);
  }, []);
  useEffect(() => {
    if (!home || k === "home") return;
    let active = true;
    setList(undefined);
    const timer = setTimeout(
      () =>
        api<{ rows: Item[]; count: number }>(
          k +
            "?" +
            new URLSearchParams({ q, department, status, page: String(page) }),
        )
          .then((x) => {
            if (active) setList(x);
          })
          .catch((e) => {
            if (active) error(e.message);
          }),
      180,
    );
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [home, k, q, department, status, page]);
  async function run(fn: () => Promise<void>) {
    if (busy) return;
    lock(true);
    error("");
    try {
      await fn();
    } catch (e) {
      error((e as Error).message);
    } finally {
      lock(false);
    }
  }
  const alert = err && (
    <p role="alert" className="rounded-lg bg-amber-50 p-3 text-amber-900">
      {err}
    </p>
  );
  if (!ready) return <p>Connecting…</p>;
  if (!home) {
    const reset = !cloud && section === "reset",
      forgot = !cloud && section === "forgot";
    return (
      <main className="login">
        <form
          key={section}
          onSubmit={(e) => {
            e.preventDefault();
            const data = Object.fromEntries(new FormData(e.currentTarget));
            run(async () => {
              await api(
                "auth/" + (reset ? "reset" : forgot ? "forgot" : "login"),
                { ...data, uid, token },
              );
              if (forgot)
                error(
                  "If the account is active, a reset link has been issued.",
                );
              else if (reset) signOut();
              else {
                await refresh();
                location.hash = "home";
              }
            });
          }}
        >
          {logo}
          <h1>
            {reset
              ? "Choose a password"
              : forgot
                ? "Reset password"
                : "Sign in"}
          </h1>
          {alert}
          {!reset && (
            <label>
              Employee ID or email
              <input name="identifier" autoComplete="username" required />
            </label>
          )}
          {!forgot && (
            <label>
              Password
              <input
                name="password"
                type="password"
                autoComplete={reset ? "new-password" : "current-password"}
                required
              />
            </label>
          )}
          <button disabled={busy}>
            {reset ? "Save password" : forgot ? "Request link" : "Sign in"}
          </button>
          {cloud ? (
            <small>
              Private review · Use only fictional data. Contact the review
              administrator for account access.
            </small>
          ) : (
            <a href={forgot || reset ? "#login" : "#forgot"}>
              {forgot || reset ? "Back to sign in" : "Forgot password?"}
            </a>
          )}
        </form>
      </main>
    );
  }
  const { me, roles, departments, managers } = home;
  const label = (items: Item[], id: number) =>
    items.find((x) => x.id === id)?.name || "—";
  const options = (items: Item[]) =>
    items.map((x) => (
      <option key={x.id} value={x.id}>
        {x.name}
      </option>
    ));
  const action = editing?.id ? "edit" : "create";
  const save = (body: object, del = false) =>
    run(async () => {
      await api(
        k + (editing?.id ? "/" + editing.id : ""),
        body,
        del ? "DELETE" : editing?.id ? "PATCH" : "POST",
      );
      edit(undefined);
      paginate(1);
      await refresh();
    });
  return (
    <div className="shell">
      <aside className={menu ? "open" : ""}>
        {logo}
        <small>WORKSPACE</small>
        {Object.entries(nav).map(
          ([key, Icon]) =>
            visible(key) && (
              <a
                key={key}
                className={k === key ? "selected" : ""}
                href={"#" + key}
                onClick={() => toggle(false)}
              >
                <Icon size={18} />
                {key === "home" ? "Overview" : key}
              </a>
            ),
        )}
        {can("sales.view") && (
          <details open={sales}>
            <summary>Sales</summary>
            {Object.entries(salesNav).map(
              ([n, label]) =>
                (n !== "reports" || can("sales.report")) && (
                  <a
                    key={n}
                    className={section === n ? "selected" : ""}
                    href={"#" + n}
                    onClick={() => toggle(false)}
                  >
                    {label}
                  </a>
                ),
            )}
          </details>
        )}
        {can("rm.view") && (
          <details open={rm}>
            <summary>Repair &amp; Modernization</summary>
            {Object.entries(rmNav).map(
              ([n, label]) =>
                (n !== "rm-reports" || can("rm.report")) && (
                  <a
                    key={n}
                    className={section === n ? "selected" : ""}
                    href={"#" + n}
                    onClick={() => toggle(false)}
                  >
                    {label}
                  </a>
                ),
            )}
          </details>
        )}
        {Object.entries(coreNav).map(
          ([a, title]) =>
            core(a) && (
              <a
                key={a}
                href={"#" + a}
                onClick={() => toggle(false)}
                className={section === a ? "selected" : ""}
              >
                {title}
              </a>
            ),
        )}
        {can("shared.references") && (
          <a
            href="#references"
            className={shared ? "selected" : ""}
            onClick={() => toggle(false)}
          >
            Shared references
          </a>
        )}
        {can("install.view") && (
          <details open={install}>
            <summary>Installation</summary>
            {Object.entries(installNav).map(
              ([n, label]) =>
                (n !== "install-reports" || can("install.report")) && (
                  <a
                    key={n}
                    className={section === n ? "selected" : ""}
                    href={"#" + n}
                    onClick={() => toggle(false)}
                  >
                    {label}
                  </a>
                ),
            )}
          </details>
        )}
        {!!home.masters?.length && (
          <details open={master}>
            <summary>Master Data</summary>
            {home.masters.map((n) => (
              <a
                key={n}
                className={section === n ? "selected" : ""}
                href={"#" + n}
                onClick={() => toggle(false)}
              >
                {n.replaceAll("-", " ")}
              </a>
            ))}
          </details>
        )}
        <button
          className="mt-auto"
          onClick={() =>
            run(async () => {
              await api("auth/logout", {});
              signOut();
            })
          }
        >
          <LogOut size={16} />
          Sign out
        </button>
      </aside>
      <main>
        <header>
          <button className="light mobile" onClick={() => toggle(!menu)}>
            <Menu />
          </button>
          <span className="capitalize">
            Lifton /{" "}
            {core(section)
              ? coreNav[section]
              : shared
                ? "Shared references"
                : install
                  ? "Installation"
                  : rm
                    ? "Repair & Modernization"
                    : sales
                      ? "Sales"
                      : master
                        ? "Master Data"
                        : k}
          </span>
          <div className="ml-auto text-right">
            <b>
              {me.first_name} {me.last_name}
            </b>
            <div>{home.title}</div>
          </div>
        </header>
        <section>
          {home.review && (
            <p className="rounded-lg bg-amber-50 p-3 text-amber-900">
              Phase 1B review · Separate database. Changes here won’t transfer
              to the main workspace.
            </p>
          )}
          {home.sales_review && (
            <p className="rounded-lg bg-amber-50 p-3 text-amber-900">
              Phase 1C · Separate sales review database · Synthetic records only
            </p>
          )}
          {home.rm_review && (
            <p className="rounded-lg bg-amber-50 p-3 text-amber-900">
              Phase 1D ·{" "}
              {home.browser_fixture ? "Browser fixture" : "R&M review"} ·
              Synthetic records only
            </p>
          )}
          {home.install_review && (
            <p className="rounded-lg bg-amber-50 p-3 text-amber-900">
              Phase 1E ·{" "}
              {home.install_fixture
                ? "Installation browser fixture"
                : "Installation review"}{" "}
              · Synthetic records only
            </p>
          )}
          {home.section1 && (
            <p className="rounded-lg bg-amber-50 p-3 text-amber-900">
              {cloud
                ? "Lifton ERP · Private review"
                : home.final_review
                  ? "Lifton final review"
                  : "Section 1"}{" "}
              · {home.s1_fixture ? "Browser fixture" : "Unified review"} ·
              Synthetic records only
            </p>
          )}
          {home.final_review &&
            (section === "home" || sales || section === "field") && (
              <nav aria-label="My activity" className="flex flex-wrap gap-2">
                {Object.entries(home.summary || {}).map(([key, summary]) => (
                  <button
                    key={key}
                    onClick={() => {
                      location.hash = key;
                      void refresh().catch((e) => error(e.message));
                    }}
                    className="light rounded-lg border px-3 py-2 text-sm"
                  >
                    <b>{key === "leave" ? "My leave" : coreNav[key]}</b> ·{" "}
                    {summary}
                  </button>
                ))}
              </nav>
            )}
          {core(section) ? (
            <Core area={section} key={section} />
          ) : shared ? (
            <SharedReferences />
          ) : install ? (
            <Installation
              key={section}
              section={section}
              grants={home.grants}
            />
          ) : rm ? (
            <RM key={section} section={section} grants={home.grants} />
          ) : sales ? (
            <Sales key={section} section={section} grants={home.grants} />
          ) : master ? (
            <Masters
              kind={section}
              key={section}
              grants={home.grants}
              refresh={refresh}
            />
          ) : (
            <>
              <div className="flex flex-wrap items-center justify-between gap-3">
                <h1 className="capitalize">
                  {k === "home" ? "Workforce overview" : k}
                </h1>
                {can(k + ".create") && (
                  <button
                    onClick={() => {
                      error("");
                      setDep(0);
                      edit({});
                    }}
                  >
                    <Plus size={17} />
                    Add {k.slice(0, -1)}
                  </button>
                )}
              </div>
              {!editing && alert}
              {k === "home" ? (
                <>
                  <p>
                    {can("employees.view")
                      ? home.global_scope
                        ? "All departments"
                        : "Your department"
                      : "Your account"}
                  </p>
                  <div className="grid gap-4 sm:grid-cols-3">
                    {[
                      ["Employees", home.total],
                      ["Active accounts", home.active],
                      ["Inactive accounts", home.total - home.active],
                    ].map(([title, n]) => (
                      <article key={title}>
                        {title}
                        <h1>{n}</h1>
                      </article>
                    ))}
                  </div>
                  <article>
                    <h2>Employees by department</h2>
                    {home.teams.map((t) => (
                      <div className="bar" key={t.department__name}>
                        <span>{t.department__name}</span>
                        <div className="rounded bg-slate-100">
                          <div
                            className="h-2 rounded bg-blue-600"
                            style={{
                              width:
                                (100 * t.total) / home.teams[0].total + "%",
                            }}
                          />
                        </div>
                        <b>{t.total}</b>
                      </div>
                    ))}
                  </article>
                </>
              ) : (
                <article>
                  <div className="filters">
                    <input
                      placeholder="Search records"
                      aria-label="Search"
                      value={q}
                      onChange={(e) => {
                        search(e.target.value);
                        paginate(1);
                      }}
                    />
                    {employee && (
                      <>
                        <select
                          aria-label="Department"
                          value={department}
                          onChange={(e) => {
                            dept(e.target.value);
                            paginate(1);
                          }}
                        >
                          <option value="">All departments</option>
                          {options(departments)}
                        </select>
                        <select
                          aria-label="Status"
                          value={status}
                          onChange={(e) => {
                            filter(e.target.value);
                            paginate(1);
                          }}
                        >
                          <option value="">All statuses</option>
                          {statuses.map((x) => (
                            <option key={x}>{x}</option>
                          ))}
                        </select>
                      </>
                    )}
                  </div>
                  <div className="overflow-auto">
                    <table>
                      <thead>
                        <tr>
                          {(k === "audit"
                            ? [
                                "Date and time",
                                "Employee ID",
                                "Action",
                                "Record ID",
                              ]
                            : employee
                              ? [
                                  "Employee",
                                  "Department",
                                  "Designation",
                                  "Status",
                                  "Account",
                                ]
                              : role
                                ? ["Role", "Scope", "Actions"]
                                : ["Name", "Branch"]
                          ).map((x) => (
                            <th key={x}>{x}</th>
                          ))}
                          <th />
                        </tr>
                      </thead>
                      <tbody>
                        {list?.rows.map((x) => (
                          <tr key={x.id}>
                            {k === "audit" ? (
                              <>
                                <td>{displayDate(x.at)}</td>
                                <td>{x.actor_label || x.username}</td>
                                <td className="capitalize">
                                  {x.action
                                    .replace(/^rm\./, "R&M.")
                                    .replace(/^install\./, "Installation.")
                                    .replaceAll(".", " · ")
                                    .replaceAll("_", " ")}
                                </td>
                                <td>{x.target}</td>
                              </>
                            ) : employee ? (
                              <>
                                <td>
                                  <b>
                                    {x.first_name} {x.last_name}
                                  </b>
                                  <div>{x.username}</div>
                                  {x.email}
                                </td>
                                <td>{label(departments, x.department)}</td>
                                <td>{x.designation}</td>
                                <td>{x.status}</td>
                                <td>
                                  <span className={x.is_active ? "badge" : ""}>
                                    {x.is_active ? "Active" : "Disabled"}
                                  </span>
                                </td>
                              </>
                            ) : (
                              <>
                                <td>
                                  <b>{x.name}</b>
                                </td>
                                {role ? (
                                  <>
                                    <td>
                                      {x.global_scope ? "Global" : "Department"}
                                    </td>
                                    <td>{x.grants.length}</td>
                                  </>
                                ) : (
                                  <td>{x.branch}</td>
                                )}
                              </>
                            )}
                            <td>
                              {employee && home.masters && (
                                <button
                                  className="light"
                                  onClick={() => view(x.id)}
                                >
                                  Profile
                                </button>
                              )}
                              {!x.locked &&
                                (!employee || x.id !== me.id) &&
                                can(k + ".edit") && (
                                  <button
                                    className="light"
                                    onClick={() => {
                                      error("");
                                      setDep(x.department);
                                      edit(x);
                                    }}
                                  >
                                    Edit
                                  </button>
                                )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  {!list
                    ? "Loading…"
                    : !list.count
                      ? "No matching records"
                      : null}
                  <div className="flex flex-wrap items-center gap-3 pt-5">
                    {list?.count} records · Page {page}
                    <button
                      className="light ml-auto"
                      disabled={page === 1}
                      onClick={() => paginate(page - 1)}
                    >
                      Previous
                    </button>
                    <button
                      className="light"
                      disabled={page * 10 >= (list?.count || 0)}
                      onClick={() => paginate(page + 1)}
                    >
                      Next
                    </button>
                  </div>
                </article>
              )}
            </>
          )}
        </section>
        {detail > 0 && (
          <Detail
            kind="employees"
            id={detail}
            grants={home.grants}
            close={() => view(0)}
          />
        )}
      </main>
      {editing && (
        <div className="overlay">
          <form
            onSubmit={(e) => {
              e.preventDefault();
              const f = new FormData(e.currentTarget);
              const data = Object.fromEntries(f);
              save(
                employee
                  ? {
                      ...data,
                      ...(f.has("birth_date")
                        ? {
                            birth_date: data.birth_date || null,
                            joining_date: data.joining_date || null,
                          }
                        : {}),
                      manager: data.manager || null,
                      ...(can("employees.activate")
                        ? { is_active: f.has("is_active") }
                        : {}),
                    }
                  : role
                    ? {
                        ...data,
                        grants: f.getAll("grants"),
                        global_scope: f.has("global_scope"),
                        own_branch: f.has("own_branch"),
                      }
                    : data,
              );
            }}
          >
            <h2 className="capitalize">
              {action} {k.slice(0, -1)}
            </h2>
            {alert}
            {(employee
              ? (["first_name", "last_name", "email"] as const)
              : role
                ? (["name"] as const)
                : (["name", "branch"] as const)
            ).map((n) => (
              <label className="capitalize" key={n}>
                {n.replace("_", " ")}
                <input
                  required={n !== "last_name"}
                  type={n === "email" ? "email" : "text"}
                  name={n}
                  defaultValue={editing[n]}
                />
              </label>
            ))}
            {employee && (
              <>
                <label>
                  Department
                  <select
                    name="department"
                    required
                    value={dep || ""}
                    onChange={(e) => setDep(Number(e.target.value))}
                  >
                    <option value="">Select department</option>
                    {options(departments)}
                  </select>
                </label>
                {!home.branches ? (
                  <label>
                    Designation
                    <input
                      name="designation"
                      defaultValue={editing.designation}
                      required
                    />
                  </label>
                ) : (
                  <>
                    <label>
                      Branch
                      <select
                        required
                        name="branch"
                        defaultValue={editing.branch || ""}
                      >
                        <option value="">Select branch</option>
                        {options(
                          home.branches.filter(
                            (x) =>
                              x.active ||
                              String(x.id) === String(editing.branch),
                          ),
                        )}
                      </select>
                    </label>
                    <label>
                      Designation
                      <select
                        key={dep}
                        required
                        name="position"
                        defaultValue={
                          dep === editing.department ? editing.position : ""
                        }
                      >
                        <option value="">Select designation</option>
                        {options(
                          home.positions.filter(
                            (x) =>
                              x.department_id === dep &&
                              (x.active || x.id === editing.position),
                          ),
                        )}
                      </select>
                    </label>
                  </>
                )}
                {can("profiles.edit") &&
                  can("profiles.view") &&
                  (
                    ["mobile", "birth_date", "address", "joining_date"] as const
                  ).map((n) => (
                    <label key={n} className="capitalize">
                      {n.replace("_", " ")}
                      <input
                        type={n.endsWith("date") ? "date" : "text"}
                        name={n}
                        defaultValue={editing[n] || ""}
                      />
                    </label>
                  ))}
                <label>
                  Reporting manager
                  <select name="manager" defaultValue={editing.manager || ""}>
                    <option value="">None</option>
                    {options(managers.filter((x) => x.id !== editing.id))}
                  </select>
                </label>
                {(!editing.id || can("employees.assign")) && (
                  <label>
                    Role
                    <select
                      required
                      name="role"
                      defaultValue={editing.role || ""}
                    >
                      <option value="">Select role</option>
                      {options(roles)}
                    </select>
                  </label>
                )}
                {can("employees.activate") && (
                  <>
                    <label>
                      Employment status
                      <select name="status" defaultValue={editing.status}>
                        {statuses.map((x) => (
                          <option key={x}>{x}</option>
                        ))}
                      </select>
                    </label>
                    <label>
                      <input
                        type="checkbox"
                        name="is_active"
                        defaultChecked={editing.is_active ?? true}
                      />{" "}
                      Enable login when employed
                    </label>
                  </>
                )}
              </>
            )}
            {role && (
              <>
                <label>
                  <input
                    type="checkbox"
                    name="global_scope"
                    defaultChecked={editing.global_scope}
                  />{" "}
                  All departments
                </label>
                {home.masters && (
                  <label>
                    <input
                      type="checkbox"
                      name="own_branch"
                      defaultChecked={editing.own_branch}
                    />{" "}
                    Restrict to own branch
                  </label>
                )}
                {home.actions.map((x) => (
                  <label key={x}>
                    <input
                      type="checkbox"
                      name="grants"
                      value={x}
                      defaultChecked={editing.grants?.includes(x)}
                    />{" "}
                    {x}
                  </label>
                ))}
              </>
            )}
            <div className="flex flex-wrap gap-2">
              {editing.id && can(k + ".delete") && (
                <button
                  type="button"
                  className="danger"
                  onClick={() =>
                    confirm(
                      employee
                        ? "Archive employee and disable access?"
                        : "Delete this record?",
                    ) && save({}, true)
                  }
                >
                  {employee ? "Archive" : "Delete"}
                </button>
              )}
              <button
                type="button"
                className="light ml-auto"
                onClick={() => {
                  edit(undefined);
                  error("");
                }}
              >
                Cancel
              </button>
              <button disabled={busy}>Save</button>
            </div>
          </form>
        </div>
      )}
    </div>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
