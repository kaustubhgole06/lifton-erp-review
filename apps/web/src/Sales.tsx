import { useEffect, useState } from "react";
import { api } from "./main";
export const salesNav: Record<string, string> = {
  sales: "Sales dashboard",
  enquiries: "Enquiries",
  follow: "Follow-ups",
  inspections: "Site inspections",
  quotes: "Quotations",
  orders: "Sales orders",
  statements: "Customer statements",
  reports: "Sales reports",
};
const reports = [
  "Enquiries",
  "Conversion register",
  "Performance",
  "Upcoming follow-ups",
  "Overdue follow-ups",
  "Lost",
  "Quotations",
  "Orders",
  "Statements",
];
const initial: Record<string, string> = {
  inspections: "Inspections",
  follow: "Follow-ups",
  quotes: "Quotations",
  orders: "Orders",
  statements: "Statements",
};
type Values = Record<string, string | number>;
type Option = Values & { id: number; name: string };
type Item = { id: number; values: Values };
type List = {
  options: Record<string, Option[]>;
  count: number;
  rows: Item[];
  metrics: Record<string, number>;
  performance: Item[];
  states: string[];
  alerts: { id: number; enquiry: number; message: string }[];
};
type Line = { lift_type: number; quantity: number; specification: string };
type Detail = {
  id: number;
  version: number;
  code: string;
  owner: string;
  status: string;
  lines: Line[];
  groups: Record<string, Values[]>;
} & Record<string, unknown>;
const forms: Record<string, string> = {
  create:
    "customer project site employee date contact phone alternate email address lines remarks",
  edit: "date contact phone alternate email address lines remarks",
  assign: "employee reason",
  respond: "status percent remarks reason next_date",
  schedule: "employee scheduled method remarks",
  complete: "response next_date remarks",
  inspect: "employee date remarks",
  findings: "date findings requirements",
  quote: "date validity amount terms remarks",
  submit: "",
  accept: "date",
  reject: "date reason",
  order: "employee date expected due advance",
  payment: "category amount date mode reference file remarks",
  attach: "file",
};
const permissions: Record<string, string> = {
  schedule: "follow",
  complete: "follow",
  findings: "inspect",
  submit: "quote",
  accept: "confirm",
  reject: "confirm",
  attach: "files",
};
const labels: Record<string, string> = {
  create: "New enquiry",
  edit: "Edit enquiry",
  assign: "Reassign",
  respond: "Record response",
  schedule: "Schedule follow-up",
  complete: "Complete follow-up",
  inspect: "Schedule inspection",
  findings: "Record findings",
  quote: "Prepare quotation",
  submit: "Submit quotation",
  accept: "Record acceptance",
  reject: "Record rejection",
  order: "Create pending order",
  payment: "Submit payment proof",
  attach: "Attach image",
};
const fieldNames: Record<string, string> = {
  date: "Date",
  employee: "Assigned employee",
  next_date: "Next follow-up (IST)",
  scheduled: "Scheduled time (IST)",
  percent: "Response %",
  expected: "Expected completion",
  advance: "Declared advance (unverified)",
  file: "JPEG / PNG · 5 MiB max",
  reason: "Reason",
  requirements: "Lift requirements",
  due: "Payment due date",
  validity: "Valid through",
  alternate: "Alternate contact",
  category: "Payment type",
};
import { displayDate } from "./WorkflowTracker";
export function grid(values: Record<string, unknown>) {
  return (
    <dl className="record-grid">
      {Object.entries(values)
        .filter(
          ([k, v]) =>
            v !== null &&
            v !== "" &&
            typeof v !== "object" &&
            ![
              "id",
              "branch_id",
              "department_id",
              "actor_id",
              "enquiry_id",
              "version",
            ].includes(k),
        )
        .map(([k, v]) => (
          <div key={k}>
            <dt>{k.replaceAll("__", " ").replaceAll("_", " ")}</dt>
            <dd>{displayDate(v)}</dd>
          </div>
        ))}
    </dl>
  );
}
function options(items: Option[]) {
  return items.map((o) => (
    <option key={o.id} value={o.id}>
      {o.name}
    </option>
  ));
}
export function Sales({
  section,
  grants,
}: {
  section: string;
  grants: string[];
}) {
  const [view, setView] = useState(initial[section] || "Enquiries"),
    [params, filter] = useState<Record<string, string>>({}),
    [page, go] = useState(1),
    [data, set] = useState<List>(),
    [item, open] = useState<Detail>(),
    [action, form] = useState(""),
    [target, select] = useState<number>(),
    [kind, link] = useState("enquiry"),
    [err, error] = useState(""),
    [busy, lock] = useState(false),
    [rev, reload] = useState(0),
    [customer, choose] = useState(0),
    [project, plan] = useState(0),
    [site, locate] = useState(0),
    [lines, requirements] = useState<Line[]>([]);
  const can = (a: string) => grants.includes("sales." + a);
  const dashboard = section === "sales",
    report = section === "reports";
  useEffect(() => {
    if (!dashboard || action || item) return;
    const timer = setInterval(() => {
      if (!document.hidden) reload((x) => x + 1);
    }, 60000);
    return () => clearInterval(timer);
  }, [dashboard, action, item]);
  const query = new URLSearchParams({
    ...params,
    view,
    page: String(page),
    reports: report ? "1" : "",
  }).toString();
  useEffect(() => {
    let live = true;
    if (!rev) set(undefined);
    const timer = setTimeout(
      () =>
        api<List>("sales?" + query)
          .then((r) => {
            if (live) set(r);
          })
          .catch((e) => {
            if (live) error(e.message);
          }),
      150,
    );
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [query, rev]);
  const opts = data?.options || {};
  const selected = opts.customers?.find((x) => x.id === customer);
  const place = opts.sites?.find((x) => x.id === site);
  const same = (x: Option) =>
    x.branch_id === (item || place)?.branch_id &&
    x.department_id === (item || place)?.department_id;
  const groups = item?.groups || {},
    ordered = !!groups.Order,
    closed =
      ordered ||
      ["Lost", "Order Done", "Not as per Our Requirements"].includes(
        item?.status || "",
      );
  function change(n: string, v: string) {
    filter({ ...params, [n]: v });
    go(1);
    error("");
  }
  async function load(id: number) {
    try {
      error("");
      open(await api<Detail>("sales/" + id));
    } catch (e) {
      error((e as Error).message);
    }
  }
  function start(a: string, n?: number, type = "enquiry") {
    error("");
    form(a);
    select(n);
    link(type);
    choose(0);
    plan(0);
    locate(0);
    requirements(
      a === "edit" && item
        ? item.lines
        : [{ lift_type: 0, quantity: 1, specification: "" }],
    );
  }
  const button = (a: string, n?: number, type?: string) =>
    can(permissions[a] || a) && (
      <button type="button" className="light" onClick={() => start(a, n, type)}>
        {labels[a]}
      </button>
    );
  const alert = err && <p role="alert">{err}</p>;
  const previous = groups.Quotations?.[0];
  const defaults: Record<string, unknown> =
    action === "edit" && item
      ? item
      : action === "create"
        ? {
            contact: selected?.primary_contact,
            phone: selected?.phone,
            email: selected?.email,
            alternate: [selected?.alternate_contact, selected?.alternate_phone]
              .filter(Boolean)
              .join(" "),
            address: place?.address,
          }
        : action === "quote" && previous
          ? previous
          : {};
  const table = (rows: Item[]) => (
    <div className="overflow-auto">
      <table>
        <thead>
          <tr>
            {Object.keys(rows[0]?.values || {}).map((n) => (
              <th key={n}>{n}</th>
            ))}
            <th />
          </tr>
        </thead>
        <tbody>
          {rows.map((x, i) => (
            <tr key={i}>
              {Object.entries(x.values).map(([k, v]) => (
                <td key={k}>
                  {k === "Status" ? (
                    <span className="badge">{v}</span>
                  ) : ["Amount", "Verified", "Pending"].includes(k) ? (
                    Number(v).toFixed(2)
                  ) : (
                    v
                  )}
                </td>
              ))}
              <td>
                {!!x.id && (
                  <button className="light" onClick={() => load(x.id)}>
                    Open
                  </button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {!rows.length && "No matching records"}
    </div>
  );
  return (
    <>
      <div className="flex flex-wrap justify-between items-center gap-3">
        <h1>{salesNav[section]}</h1>
        {(dashboard || section === "enquiries") && (
          <div className="flex gap-3 items-center">
            {grants.includes("customers.create") &&
              grants.includes("customers.view") && (
                <a href="#customers">Register customer</a>
              )}
            {data && button("create")}
          </div>
        )}
      </div>
      {!item && !action && alert}
      <article>
        <div className="filters">
          {report && (
            <select
              aria-label="Report"
              value={view}
              onChange={(e) => {
                setView(e.target.value);
                go(1);
              }}
            >
              {reports.map((n) => (
                <option key={n}>{n}</option>
              ))}
            </select>
          )}
          <input
            aria-label="Search"
            value={params.q || ""}
            placeholder="Search records"
            onChange={(e) => change("q", e.target.value)}
          />
          {["start", "end"].map((n) => (
            <label key={n}>
              {n === "start" ? "From" : "Through"}
              <input
                type="date"
                value={params[n] || ""}
                onChange={(e) => change(n, e.target.value)}
              />
            </label>
          ))}
          {[
            "employee",
            "branch",
            "customer",
            "project",
            "status",
            ...(section === "follow" ? ["period"] : []),
          ].map((n) => (
            <select
              key={n}
              aria-label={n}
              value={params[n] || ""}
              onChange={(e) => change(n, e.target.value)}
            >
              <option value="">All · {n}</option>
              {n === "status" || n === "period"
                ? (n === "period"
                    ? ["Day", "Week", "Month"]
                    : data?.states || []
                  ).map((x) => <option key={x}>{x}</option>)
                : n === "branch"
                  ? Array.from(
                      new Map(
                        opts.sites?.map((x) => [x.branch_id, x.branch__name]),
                      ),
                    ).map(([id, name]) => (
                      <option key={id} value={id}>
                        {name}
                      </option>
                    ))
                  : options(opts[n === "employee" ? "people" : n + "s"] || [])}
            </select>
          ))}
          <button
            className="light"
            onClick={() => {
              filter({});
              go(1);
            }}
          >
            Clear
          </button>
        </div>
        {report && can("export") && (
          <div className="flex gap-4">
            {["pdf", "xlsx"].map((x) => (
              <a
                key={x}
                className="text-blue-700"
                href={"/api/v1/sales?" + query + "&download=" + x}
              >
                Download {x.toUpperCase()}
              </a>
            ))}
          </div>
        )}
        {!data ? (
          "Loading…"
        ) : (
          <>
            {dashboard && (
              <>
                <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                  {Object.entries(data.metrics).map(([n, v]) => (
                    <button
                      key={n}
                      className={view === n ? "" : "light"}
                      onClick={() => {
                        setView(n);
                        go(1);
                      }}
                    >
                      {n === "Enquiries" ? "Total enquiries" : n} ·{" "}
                      {n === "Conversion"
                        ? ((v * 100) / (data.metrics.Enquiries || 1)).toFixed(
                            1,
                          ) + "%"
                        : v}
                    </button>
                  ))}
                </div>
                {data.alerts.length > 0 && (
                  <h2 className="mt-5">My notifications</h2>
                )}
                {data.alerts.map((x) => (
                  <div className="flex gap-3 py-1" key={x.id}>
                    <button className="light" onClick={() => load(x.enquiry)}>
                      {x.message}
                    </button>
                    <button
                      onClick={async () => {
                        try {
                          await api("sales/" + x.id, { action: "read" });
                          reload((x) => x + 1);
                        } catch (e) {
                          error((e as Error).message);
                        }
                      }}
                    >
                      Dismiss
                    </button>
                  </div>
                ))}
              </>
            )}
            <h2 className="mt-5">{view}</h2>
            {table(data.rows)}
            <div className="flex gap-2 items-center mt-4">
              {data.count} records · Page {page}
              <button
                className="light ml-auto"
                disabled={page === 1}
                onClick={() => go(page - 1)}
              >
                Previous
              </button>
              <button
                className="light"
                disabled={page * 10 >= data.count}
                onClick={() => go(page + 1)}
              >
                Next
              </button>
            </div>
            {dashboard && (
              <>
                <h2 className="mt-6">Employee performance</h2>
                {table(data.performance)}
              </>
            )}
          </>
        )}
      </article>
      {item && !action && (
        <div className="overlay">
          <article className="sales-detail">
            <div className="flex justify-between">
              <h2>
                {item.code} · {item.status}
              </h2>
              <button
                onClick={() => {
                  open(undefined);
                  error("");
                }}
              >
                Close
              </button>
            </div>
            {alert}
            {grid(item)}
            {item.lines.map((x, i) => (
              <div className="my-3" key={i}>
                {grid(x as unknown as Values)}
              </div>
            ))}
            <div className="flex gap-2 flex-wrap my-4">
              {!closed && (
                <>
                  {!groups.Inspections.length && button("edit")}
                  {button("assign")}
                  {button("respond")}
                  {button("schedule")}
                  {button("inspect")}
                  {groups.Inspections.some((x) => x.actual) &&
                    previous?.status !== "Accepted" &&
                    button("quote")}
                </>
              )}
              {button("attach")}
              {ordered && button("payment")}
            </div>
            {Object.entries(groups)
              .filter(([, rows]) => rows.length)
              .map(([title, rows]) => (
                <div key={title}>
                  <h2 className="mt-4">{title}</h2>
                  {rows.map((x, i) => (
                    <div key={i} className="border-t border-slate-200 py-3">
                      {grid(x)}
                      <div className="flex flex-wrap gap-2 mt-2">
                        {!closed &&
                          title === "Follow-ups" &&
                          !x.completed &&
                          button("complete", Number(x.id))}
                        {title === "Inspections" && (
                          <>
                            {!closed &&
                              !x.actual &&
                              button("findings", Number(x.id))}
                            {button("attach", Number(x.id), "inspection")}
                          </>
                        )}
                        {title === "Quotations" && (
                          <>
                            {!closed &&
                              i === 0 &&
                              (x.status === "Draft" ? (
                                button("submit", Number(x.id))
                              ) : x.status === "Submitted" ? (
                                <>
                                  {button("accept", Number(x.id))}
                                  {button("reject", Number(x.id))}
                                </>
                              ) : (
                                x.status === "Accepted" &&
                                button("order", Number(x.id))
                              ))}
                            {button("attach", Number(x.id), "quote")}
                          </>
                        )}
                        {title === "Order" &&
                          button("attach", Number(x.id), "order")}
                        {can("files") &&
                          ["Quotations", "Attachments", "Payments"].includes(
                            title,
                          ) && (
                            <a
                              className="text-blue-700"
                              href={
                                "/api/v1/sales/" +
                                item.id +
                                "/" +
                                (title === "Quotations"
                                  ? "quotation"
                                  : title === "Payments"
                                    ? "proof"
                                    : "attachment") +
                                "/" +
                                x.id
                              }
                            >
                              Download{" "}
                              {title === "Quotations"
                                ? "development PDF"
                                : "image"}
                            </a>
                          )}
                      </div>
                    </div>
                  ))}
                </div>
              ))}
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
              const f = new FormData(e.currentTarget);
              const body: Record<string, unknown> = {
                action,
                version: item?.version,
                target,
                kind,
              };
              for (const [n, v] of f) if (v !== "") body[n] = v;
              if (["edit", "create"].includes(action)) body.lines = lines;
              if (
                ["accept", "reject", "order", "submit", "payment"].includes(
                  action,
                ) &&
                !confirm(labels[action] + "?")
              )
                return;
              lock(true);
              error("");
              try {
                if (f.has("file"))
                  for (const [n, v] of Object.entries(body))
                    if (v !== undefined && n !== "file") f.set(n, String(v));
                const res = await api<{ id: number }>(
                  "sales" + (item ? "/" + item.id : ""),
                  f.has("file") ? f : body,
                );
                form("");
                reload((x) => x + 1);
                await load(res.id);
              } catch (e) {
                error((e as Error).message);
              } finally {
                lock(false);
              }
            }}
          >
            <h2>
              {action === "quote" && previous
                ? "Revise quotation"
                : labels[action]}
            </h2>
            {action === "order" && (
              <p>
                Pending Accounts verification. This reserves order and job
                numbers without releasing production.
              </p>
            )}
            {forms[action]
              .split(" ")
              .filter(Boolean)
              .map((n) => {
                const required =
                  !["remarks", "alternate", "next_date", "advance"].includes(
                    n,
                  ) && !(n === "reason" && action === "respond");
                if (n === "lines")
                  return (
                    <fieldset key={n}>
                      <legend>Lift requirements</legend>
                      {lines.map((line, i) => {
                        const update = (v: Partial<Line>) =>
                          requirements(
                            lines.map((x, j) => (j === i ? { ...x, ...v } : x)),
                          );
                        return (
                          <div className="my-2" key={i}>
                            <select
                              aria-label="Lift type"
                              required
                              value={line.lift_type || ""}
                              onChange={(e) =>
                                update({ lift_type: Number(e.target.value) })
                              }
                            >
                              <option value="">Select lift type</option>
                              {options((opts.types || []).filter(same))}
                            </select>
                            <input
                              aria-label="Quantity"
                              type="number"
                              min={1}
                              required
                              value={line.quantity || ""}
                              onChange={(e) =>
                                update({ quantity: Number(e.target.value) })
                              }
                            />
                            <input
                              required
                              placeholder="Specification"
                              value={line.specification}
                              onChange={(e) =>
                                update({ specification: e.target.value })
                              }
                            />
                            {lines.length > 1 && (
                              <button
                                type="button"
                                className="light"
                                onClick={() =>
                                  requirements(lines.filter((_, j) => i !== j))
                                }
                              >
                                Remove
                              </button>
                            )}
                          </div>
                        );
                      })}
                      <button
                        type="button"
                        className="light"
                        onClick={() =>
                          requirements([
                            ...lines,
                            { lift_type: 0, quantity: 1, specification: "" },
                          ])
                        }
                      >
                        Add lift
                      </button>
                    </fieldset>
                  );
                const type = ["date", "expected", "validity", "due"].includes(n)
                  ? "date"
                  : ["scheduled", "next_date"].includes(n)
                    ? "datetime-local"
                    : ["amount", "advance", "percent"].includes(n)
                      ? "number"
                      : ["file", "email"].includes(n)
                        ? n
                        : "text";
                const choices =
                  n === "customer"
                    ? opts.customers
                    : n === "project"
                      ? opts.projects?.filter((x) => x.customer_id === customer)
                      : n === "site"
                        ? opts.sites?.filter((x) => x.project_id === project)
                        : n === "employee"
                          ? opts.people?.filter(same)
                          : null;
                return (
                  <label className="capitalize" key={n}>
                    {fieldNames[n] || n} {required ? "*" : ""}
                    {choices || n === "status" ? (
                      <select
                        required
                        name={n}
                        key={
                          n === "project"
                            ? customer
                            : n === "site"
                              ? project
                              : 0
                        }
                        defaultValue=""
                        onChange={(e) => {
                          const v = Number(e.target.value);
                          if (n === "customer") {
                            choose(v);
                            plan(0);
                            locate(0);
                          }
                          if (n === "project") {
                            plan(v);
                            locate(0);
                          }
                          if (n === "site") locate(v);
                        }}
                      >
                        <option value="">Select</option>
                        {choices
                          ? options(choices)
                          : [
                              "In Process",
                              "Lost",
                              "Not as per Our Requirements",
                            ].map((x) => <option key={x}>{x}</option>)}
                      </select>
                    ) : (
                      <input
                        key={customer + "-" + site}
                        name={n}
                        type={type}
                        required={required}
                        defaultValue={String(defaults[n] ?? "")}
                        min={type === "number" ? 0 : undefined}
                        max={n === "percent" ? 100 : undefined}
                        step={
                          type === "number" && n !== "percent"
                            ? "0.01"
                            : undefined
                        }
                        accept={
                          type === "file" ? "image/jpeg,image/png" : undefined
                        }
                      />
                    )}
                  </label>
                );
              })}
            {alert}
            <div className="flex gap-2">
              <button
                type="button"
                className="light"
                onClick={() => {
                  form("");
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
    </>
  );
}
