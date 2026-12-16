import { useEffect, useState } from "react";
import { api } from "./main";
import { grid } from "./Sales";
import {
  WorkflowTracker,
  displayDate,
  type WorkflowStage,
} from "./WorkflowTracker";
export const installNav: Record<string, string> = {
  "install-dashboard": "Dashboard",
  "install-jobs": "Jobs",
  "install-gad": "GAD status",
  "install-activities": "Activities",
  "install-contractors": "Assignments",
  "install-bills": "Bills",
  "install-material": "Materials",
  "install-testing": "Testing",
  "install-handover": "Handover",
  "install-reports": "Reports",
};
type Fields = Record<string, string>;
type Option = {
  id: number;
  name: string;
  branch?: number;
  department?: number;
  lift: number;
  lift_name: string;
};
type Options = Record<string, Option[]>;
type Data = {
  today: string;
  notice: string;
  metrics: Record<string, number>;
  filters: Record<string, string[]>;
  count: number;
  rows: { id: number; values: Fields }[];
  reports: string[];
  options: Options;
  forms: Record<
    string,
    {
      title: string;
      fields: {
        key: string;
        type: string;
        required: boolean;
        choices?: string[];
      }[];
    }
  >;
};
type Job = {
  code: string;
  version: number;
  id: number;
  drawing: number;
  branch: number;
  department: number;
  stages: WorkflowStage[];
  groups: Record<string, Fields[]>;
  files: Option[];
  blocked: Fields;
  options: Options;
};
const labels: Fields = {
  gad: "General Arrangement Drawing",
  work: "Work description",
  expected: "Expected completion",
  assigned: "Assignment date",
  required: "Required date",
  assignment: "Contractor assignment",
  retest_of: "Previous inspection for retest",
  finished: "Reported finish",
  approved: "Approval date",
  employee: "Responsible employee",
  confirmation: "Customer confirmation",
  file: "Supporting file",
  proof: "Completion proof",
  sequence: "OD-01 activity",
  amount: "Claimed amount",
};
function select(rows: Option[]) {
  return Array.from(new Map(rows.map((x) => [x.id, x])).values()).map((x) => (
    <option key={x.id} value={x.id}>
      {x.name}
    </option>
  ));
}
const choices = (values: string[]) =>
  values.map((v) => <option key={v}>{v}</option>);
export function Installation({
  section,
  grants,
}: {
  section: string;
  grants: string[];
}) {
  const title = installNav[section],
    dash = title === "Dashboard",
    report = title === "Reports";
  const [data, set] = useState<Data>(),
    [item, open] = useState<Job>(),
    [view, show] = useState(dash || report ? "Jobs" : title),
    [page, go] = useState(1),
    [filters, filter] = useState<Fields>({}),
    [error, warn] = useState(""),
    [busy, lock] = useState(false),
    [action, form] = useState(""),
    [draft, edit] = useState<Fields>({}),
    [tick, reload] = useState(0),
    [loading, wait] = useState(true);
  const query = new URLSearchParams({
    ...filters,
    view,
    report: report ? "1" : "",
    page: String(page),
  }).toString();
  useEffect(() => {
    let active = true;
    wait(true);
    const timer = setTimeout(
      () =>
        api<Data>("install?" + query)
          .then((d) => {
            if (active) set(d);
          })
          .catch((e) => {
            if (active) warn(e.message);
          })
          .finally(() => {
            if (active) wait(false);
          }),
      200,
    );
    return () => {
      active = false;
      clearTimeout(timer);
    };
  }, [query, tick]);
  async function load(id: number) {
    lock(true);
    warn("");
    try {
      open(await api<Job>("install/" + id));
    } catch (e) {
      warn((e as Error).message);
    } finally {
      lock(false);
    }
  }
  if (!data) return <p>{error || "Loading installation records…"}</p>;
  const o = { ...data.options, ...item?.options },
    order = o.orders.find((x) => x.id === Number(draft.order)),
    branch = item?.branch ?? order?.branch,
    department =
      item?.department ??
      o.staff.find((x) => x.id === Number(draft.engineer))?.department;
  function begin(a: string) {
    warn("");
    form(a);
    edit({});
  }
  const alert = error && (
    <p role="alert" className="bg-red-50 p-3 text-red-900">
      {error}
    </p>
  );
  const buttons = Object.entries(data.forms).map(([a, f]) => {
    if (Boolean(item) === ["plan", "configure"].includes(a)) return null;
    const reason =
      item?.blocked[a] ||
      (a === "plan" && !o.orders.length
        ? "No unused order and lift match this branch and site."
        : "");
    return (
      <div key={a}>
        <button disabled={busy || !!reason} onClick={() => begin(a)}>
          {f.title}
        </button>
        {reason && <small className="block max-w-52">{reason}</small>}
      </div>
    );
  });
  return (
    <>
      <h1>Installation · {title}</h1>
      <p>{data.notice}</p>
      <div className="filters">
        {report && (
          <select
            aria-label="Report"
            value={view}
            onChange={(e) => {
              show(e.target.value);
              go(1);
            }}
          >
            {choices(data.reports)}
          </select>
        )}
        {[
          "q",
          "start",
          "end",
          "employee",
          "branch",
          "project",
          "contractor",
          "status",
        ].map((k) => {
          const props = {
            value: filters[k] || "",
            onChange: (e: { target: { value: string } }) => {
              filter({ ...filters, [k]: e.target.value });
              go(1);
              warn("");
            },
          };
          return (
            <label key={k} className="capitalize">
              {k === "q"
                ? "Search"
                : k === "start"
                  ? "Start from"
                  : k === "end"
                    ? "Start through"
                    : k}
              {["q", "start", "end"].includes(k) ? (
                <input type={k === "q" ? "search" : "date"} {...props} />
              ) : (
                <select {...props}>
                  <option value="">All</option>
                  {choices(data.filters[k] || [])}
                </select>
              )}
            </label>
          );
        })}
        <button
          className="light"
          onClick={() => {
            filter({});
            go(1);
            warn("");
          }}
        >
          Reset
        </button>
        {report &&
          grants.includes("install.export") &&
          ["pdf", "xlsx"].map((k) => (
            <a
              key={k}
              className="underline"
              download
              href={"/api/v1/install?" + query + "&download=" + k}
            >
              {k.toUpperCase()}
            </a>
          ))}
      </div>
      {dash && (
        <div className="grid gap-3 grid-cols-2 lg:grid-cols-4 my-5">
          {Object.entries(data.metrics).map(([k, v]) => (
            <button
              className={view === k ? "" : "light"}
              key={k}
              onClick={() => {
                show(k);
                go(1);
              }}
            >
              {k}
              <strong className="block text-2xl">{v}</strong>
            </button>
          ))}
        </div>
      )}
      {!item && !report && <div className="filters">{buttons}</div>}
      {!item && !action && alert}
      <article className="overflow-x-auto">
        <h2>
          {view} · {data.count}
        </h2>
        {loading ? (
          <p>Loading…</p>
        ) : !data.rows.length ? (
          <p>
            No matching records. Check filters or open Jobs to prepare an
            installation from a Sales order.
          </p>
        ) : (
          <table>
            <thead>
              <tr>
                {Object.keys(data.rows[0].values).map((k) => (
                  <th key={k}>{k}</th>
                ))}
                <th>Details</th>
              </tr>
            </thead>
            <tbody>
              {data.rows.map(({ id, values }, i) => (
                <tr key={i}>
                  {Object.entries(values).map(([k, v]) => (
                    <td key={k}>
                      {k === "Status" ? (
                        <span className="badge">{v}</span>
                      ) : (
                        displayDate(v)
                      )}
                    </td>
                  ))}
                  <td>
                    <button disabled={busy} onClick={() => load(id)}>
                      Open
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <div className="filters">
          <button disabled={page === 1} onClick={() => go(page - 1)}>
            Previous
          </button>
          Page {page}
          <button
            disabled={page * 10 >= data.count}
            onClick={() => go(page + 1)}
          >
            Next
          </button>
        </div>
      </article>
      {item && !action && (
        <div className="overlay">
          <article className="sales-detail">
            <div className="filters">
              <h2>{item.code}</h2>
              <button
                onClick={() => {
                  open(undefined);
                  warn("");
                }}
              >
                Close
              </button>
            </div>
            {alert}
            {grid(item.groups.Installation[0])}
            <p className="p-3 bg-amber-50 text-amber-900">
              Accounts verification and production release are pending. Progress
              is reported only. Final handover is blocked.
            </p>
            <p>
              Use Record inspection to enter defects, corrective actions or a
              retest. Saved drafts and inspections appear below.
            </p>
            <div className="filters">{buttons}</div>
            {["Handover drafts", "Inspections"].map(
              (k) =>
                item.groups[k]?.length > 0 && (
                  <section key={k}>
                    <h2>{k} · Latest</h2>
                    {grid(item.groups[k][0])}
                  </section>
                ),
            )}
            <p>
              Contractor bill route · Submission → Installation verification →
              Project manager decision → Accounts verification → Authorized
              approval → Payment. Decisions and payment are blocked under OD-07.
            </p>
            <div className="filters">
              {item.files.map((f) => (
                <a
                  className="underline"
                  download
                  key={f.id}
                  href={"/api/v1/install/" + item.id + "/file/" + f.id}
                >
                  {f.name}
                </a>
              ))}
            </div>
            <WorkflowTracker
              stages={item.stages}
              title="Installation progress"
            />
            {Object.entries(item.groups).map(
              ([k, rows]) =>
                k !== "Installation" &&
                !(
                  ["Handover drafts", "Inspections"].includes(k) &&
                  rows.length === 1
                ) &&
                rows.length > 0 && (
                  <section key={k}>
                    <h2>{k}</h2>
                    {rows.map((r, i) => (
                      <div className="border-b py-2" key={i}>
                        {grid(r)}
                      </div>
                    ))}
                  </section>
                ),
            )}
          </article>
        </div>
      )}
      {action && (
        <div className="overlay">
          <form
            className="master-dialog"
            onSubmit={async (e) => {
              e.preventDefault();
              if (busy) return;
              lock(true);
              warn("");
              const f = new FormData(e.currentTarget);
              f.set("action", action);
              if (item) {
                f.set("version", String(item.version));
                f.set("drawing", String(item.drawing));
              }
              if (
                !e.currentTarget.querySelector<HTMLInputElement>(
                  "input[type=file]",
                )?.files?.length
              )
                f.delete("file");
              try {
                const result = await api<{ id: number }>(
                  "install" + (item ? "/" + item.id : ""),
                  f,
                );
                begin("");
                reload(tick + 1);
                if (result.id) await load(result.id);
              } catch (e) {
                warn((e as Error).message);
              } finally {
                lock(false);
              }
            }}
          >
            <h2>{data.forms[action].title}</h2>
            {action === "activity" && (
              <p>
                Choose one employee or contractor. A reported 100% does not
                approve the activity.
              </p>
            )}
            {action === "configure" && (
              <p>Development definitions apply to new jobs only.</p>
            )}
            {action === "handover" && (
              <p>
                Draft only. Approvals and receipt verification remain pending.
              </p>
            )}
            {data.forms[action].fields.map(
              ({ key: k, type, choices: vals, required }) => {
                let opts: Option[] | undefined = o[k];
                if (k === "order") opts = o.orders;
                if (k === "lift")
                  opts = o.orders
                    .filter((x) => x.id === order?.id)
                    .map((x) => ({ ...x, id: x.lift, name: x.lift_name }));
                if (
                  ["engineer", "employee", "manager", "inspector"].includes(k)
                )
                  opts = o.staff.filter(
                    (x) =>
                      x.branch === branch &&
                      (k === "engineer" || x.department === department),
                  );
                if (["material", "contractor"].includes(k))
                  opts = o[k].filter((x) => x.branch === branch);
                if (k === "assignment" && action === "activity")
                  opts = o.assignment.slice(0, 1);
                const props = {
                  name: k,
                  required:
                    required ||
                    (k === "reason" && !!o.assignment?.length) ||
                    (k === "blocking_reason" && draft.status === "Blocked"),
                  value:
                    draft[k] ??
                    ([
                      "assigned",
                      "prepared",
                      "submitted",
                      "approved",
                      "date",
                      "start",
                    ].includes(k)
                      ? data.today
                      : ""),
                  onChange: (e: { target: { value: string } }) => {
                    const v = e.target.value,
                      next = { ...draft, [k]: v };
                    if (k === "order") {
                      delete next.lift;
                      delete next.engineer;
                      delete next.manager;
                    }
                    if (k === "engineer") delete next.manager;
                    if (v && k === "employee") delete next.assignment;
                    if (v && k === "assignment") delete next.employee;
                    edit(next);
                  },
                };
                return (
                  <label key={k} className="capitalize">
                    {k === "file"
                      ? action === "bill"
                        ? "Invoice"
                        : action === "gad"
                          ? "Drawing file"
                          : "Evidence"
                      : labels[k] || k.replaceAll("_", " ")}
                    {props.required ? " *" : ""}
                    {opts || vals?.length ? (
                      <select {...props}>
                        <option value="">Select…</option>
                        {opts ? select(opts) : choices(vals || [])}
                      </select>
                    ) : type === "file" ? (
                      <input
                        type="file"
                        name={k}
                        required={required}
                        accept="image/png,image/jpeg,application/pdf"
                      />
                    ) : (
                      <input
                        {...props}
                        type={type}
                        step={
                          k === "quantity"
                            ? ".001"
                            : ["amount", "agreed"].includes(k)
                              ? ".01"
                              : undefined
                        }
                      />
                    )}
                  </label>
                );
              },
            )}
            <div className="col-span-full">
              {alert}
              <button type="submit" disabled={busy}>
                {busy ? "Saving…" : "Save"}
              </button>{" "}
              <button
                className="light"
                type="button"
                disabled={busy}
                onClick={() => begin("")}
              >
                Cancel
              </button>
            </div>
          </form>
        </div>
      )}
    </>
  );
}
