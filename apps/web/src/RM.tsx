import { useState, useEffect } from "react";
import { api } from "./main";
import { grid } from "./Sales";
import { WorkflowTracker, type WorkflowStage } from "./WorkflowTracker";
export const rmNav: Record<string, string> = {
  "rm-dashboard": "Dashboard",
  "rm-enquiries": "Enquiries",
  "rm-inspections": "Site inspections",
  "rm-evaluations": "Technical evaluations",
  "rm-quotes": "Quotations",
  "rm-jobs": "Jobs",
  "rm-material": "Material requirements",
  "rm-payments": "Payment milestones",
  "rm-progress": "Work progress",
  "rm-testing": "Testing and safety",
  "rm-handover": "Handover",
  "rm-reports": "Reports",
};
type Values = Record<string, string | number>;
type Fields = Record<string, string>;
type List = {
  rows: { id: number; values: Values }[];
  count: number;
  states: string[];
  metrics: Record<string, number>;
  options: Record<string, Values[]>;
  forms: Fields;
  categories: string[];
  milestones: string[];
  progress_states: string[];
  work_types: string[];
  reports: string[];
  notice: string;
};
type Detail = {
  id: number;
  version: number;
  info: Values;
  branch: number;
  department: number;
  groups: Record<string, Values[]>;
  stages: WorkflowStage[];
  actions: string[];
};
const names: Fields = {
  create: "New enquiry",
  assign: "Reassign",
  respond: "Update response",
  inspect: "Record inspection",
  evaluate: "Record evaluation",
  quote: "Draft quotation",
  submit: "Submit quotation",
  accept: "Record acceptance",
  reject: "Record rejection",
  job: "Create job",
  correct_type: "Correct work type",
  material: "Request material",
  payment: "Submit payment",
  progress: "Log progress",
  safety: "Record safety inspection",
  prepare: "Prepare handover",
  attach: "Attach evidence",
};
const chain = ["customer", "project", "site", "lift"];
function choices(rows: Values[], key = "id") {
  return [
    ...new Map(
      rows.map((r) => [
        String(r[key]),
        r[key === "id" ? "name" : key + "_name"],
      ]),
    ).entries(),
  ].map(([id, name]) => (
    <option key={id} value={id}>
      {name}
    </option>
  ));
}
const strings = (a: string[]) => a.map((x) => <option key={x}>{x}</option>);
export function RM({ section, grants }: { section: string; grants: string[] }) {
  const title = rmNav[section],
    report = title === "Reports",
    dash = title === "Dashboard",
    files = grants.includes("rm.files");
  const [view, show] = useState(report || dash ? "Enquiries" : title),
    [filters, filter] = useState<Fields>({}),
    [page, go] = useState(1),
    [data, set] = useState<List>(),
    [item, open] = useState<Detail>(),
    [action, form] = useState(""),
    [draft, edit] = useState<Fields>({}),
    [error, warn] = useState(""),
    [busy, lock] = useState(false),
    [tick, reload] = useState(0),
    [loading, wait] = useState(true);
  const query = new URLSearchParams({
    ...filters,
    view,
    page: String(page),
    report: report ? "1" : "",
  }).toString();
  useEffect(() => {
    let alive = true;
    wait(true);
    const timer = setTimeout(
      () =>
        api<List>("rm?" + query)
          .then((x) => {
            if (alive) set(x);
          })
          .catch((e) => {
            if (alive) warn(e.message);
          })
          .finally(() => {
            if (alive) wait(false);
          }),
      180,
    );
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [query, tick]);
  async function load(id: number) {
    warn("");
    lock(true);
    try {
      open(await api<Detail>("rm/" + id));
    } catch (e) {
      warn((e as Error).message);
    } finally {
      lock(false);
    }
  }
  if (!data) return <p>{error || "Loading records…"}</p>;
  const o = data.options,
    lift = o.lifts.find((x) => String(x.id) === draft.lift),
    quote = item?.groups.quotation[0];
  function begin(a: string, values: Fields = {}) {
    warn("");
    edit(values);
    form(a);
  }
  const alert = error && (
    <p role="alert" className="bg-red-50 text-red-800 p-3">
      {error}
    </p>
  );
  function attachments(group: string, id: string | number) {
    return (
      files &&
      [
        "enquiry",
        "inspection",
        "evaluation",
        "quotation",
        "job",
        "material",
        "test",
        "handover",
        "progress",
      ].includes(group) && (
        <button
          className="light"
          onClick={() =>
            begin("attach", { section: group, target: String(id) })
          }
        >
          Attach evidence
        </button>
      )
    );
  }
  return (
    <>
      <h1>R&amp;M · {title}</h1>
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
            {strings(data.reports)}
          </select>
        )}
        {[
          "q",
          "start",
          "end",
          "branch",
          "customer",
          "project",
          "employee",
          "status",
        ].map((k) => {
          const props = {
            "aria-label": k === "q" ? "Search" : k,
            value: filters[k] || "",
            onChange: (e: { target: { value: string } }) => {
              filter({
                ...filters,
                [k]: e.target.value,
                ...(k === "branch"
                  ? { customer: "", project: "", employee: "" }
                  : k === "customer"
                    ? { project: "" }
                    : {}),
              });
              go(1);
              warn("");
            },
          };
          return (
            <label key={k} className="capitalize">
              {k === "q" ? "Search" : k}
              {["q", "start", "end"].includes(k) ? (
                <input type={k === "q" ? "search" : "date"} {...props} />
              ) : (
                <select {...props}>
                  <option value="">All</option>
                  {k === "status"
                    ? strings(data.states)
                    : k === "employee"
                      ? choices(
                          [...o.engineer, ...o.manager, ...o.inspector].filter(
                            (x) =>
                              !filters.branch ||
                              String(x.branch) === filters.branch,
                          ),
                        )
                      : choices(
                          o.lifts.filter(
                            (x) =>
                              (k === "branch" ||
                                !filters.branch ||
                                String(x.branch) === filters.branch) &&
                              (k !== "project" ||
                                !filters.customer ||
                                String(x.customer) === filters.customer),
                          ),
                          k,
                        )}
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
          grants.includes("rm.export") &&
          ["pdf", "xlsx"].map((k) => (
            <a
              key={k}
              className="underline"
              download
              href={"/api/v1/rm?" + query + "&download=" + k}
            >
              {k.toUpperCase()}
            </a>
          ))}
        {(dash || title === "Enquiries") && grants.includes("rm.create") && (
          <button onClick={() => begin("create")}>New enquiry</button>
        )}
      </div>
      {dash && (
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 my-4">
          {Object.entries(data.metrics).map(([k, v]) => (
            <button
              key={k}
              className={view === k ? "" : "light"}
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
      {!item && !action && alert}
      <article className="overflow-x-auto">
        <h2>
          {view} · {data.count}
        </h2>
        {loading ? (
          <p>Loading…</p>
        ) : data.rows.length ? (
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
                      {k === "Status" ? <span className="badge">{v}</span> : v}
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
        ) : (
          <p>No matching records.</p>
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
              <h2>
                {item.info.code} · {item.info.status}
              </h2>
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
            <p>
              {data.notice} Production release, payment verification and final
              handover are blocked.
            </p>
            <div className="filters">
              {item.actions.map((a) => (
                <button key={a} onClick={() => begin(a)}>
                  {names[a]}
                </button>
              ))}
              {attachments("enquiry", item.id)}
            </div>
            {item.groups.job?.length > 0 &&
              !data.work_types.includes(
                String(item.groups.job[0].work_type),
              ) && (
                <p role="alert">
                  Existing work type “{item.groups.job[0].work_type}” is outside
                  the configured R&amp;M categories. An authorized job creator
                  can correct it.
                </p>
              )}
            {!!item.stages?.length && (
              <WorkflowTracker
                title="Work progress · planning only"
                stages={item.stages}
                onUpdate={
                  item.actions.includes("progress")
                    ? (milestone) => begin("progress", { milestone })
                    : undefined
                }
              />
            )}
            {grid(item.info)}
            {Object.entries(item.groups).map(
              ([g, rows]) =>
                rows.length > 0 && (
                  <section key={g}>
                    <h2 className="capitalize">
                      {g === "progress" ? "Progress history" : g}
                    </h2>
                    {rows.map((r, i) => (
                      <div key={i} className="border-b py-3">
                        {grid(r)}
                        {attachments(g, r.id)}
                        {files &&
                          ["quotation", "payment", "documents"].includes(g) && (
                            <a
                              className="underline ml-3"
                              download
                              href={
                                "/api/v1/rm/" + item.id + "/" + g + "/" + r.id
                              }
                            >
                              Download{" "}
                              {g === "quotation" ? "quotation PDF" : "image"}
                            </a>
                          )}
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
              if (item) f.set("version", String(item.version));
              if (action === "attach") {
                f.set("section", draft.section);
                f.set("target", draft.target);
              } else if (quote) f.set("target", String(quote.id));
              try {
                const res = await api<{ id: number }>(
                  "rm" + (item ? "/" + item.id : ""),
                  f,
                );
                begin("");
                reload(tick + 1);
                await load(res.id);
              } catch (err) {
                warn((err as Error).message);
              } finally {
                lock(false);
              }
            }}
          >
            <h2>
              {names[action]} {quote?.code}
            </h2>
            {["safety", "prepare"].includes(action) && <p>{data.notice}</p>}
            {action === "progress" && (
              <p>
                Record planning progress from 0 to 99%. Actual date refers to
                the reported activity. This entry cannot release production or
                approve handover.
              </p>
            )}
            {["create", "evaluate"].includes(action) && (
              <p>Specify repairs, modernization or both.</p>
            )}
            {data.forms[action]
              .split(" ")
              .filter(Boolean)
              .map((k) => {
                if (k === "blocking_reason" && draft.status !== "Blocked")
                  return null;
                const i = chain.indexOf(k),
                  branch = item?.branch || lift?.branch;
                const opts =
                  k === "work_type"
                    ? strings(data.work_types)
                    : k === "status" && action === "progress"
                      ? strings(data.progress_states)
                      : i >= 0
                        ? choices(
                            o.lifts.filter((x) =>
                              chain
                                .slice(0, i)
                                .every(
                                  (parent) =>
                                    String(x[parent]) === draft[parent],
                                ),
                            ),
                            k === "lift" ? "id" : k,
                          )
                        : [
                              "engineer",
                              "inspector",
                              "manager",
                              "owner",
                              "material",
                            ].includes(k)
                          ? choices(
                              o[
                                k === "owner"
                                  ? "engineer"
                                  : k === "material"
                                    ? "materials"
                                    : k
                              ].filter(
                                (x) =>
                                  x.branch === branch &&
                                  (!item ||
                                    k === "material" ||
                                    x.department === item.department),
                              ),
                            )
                          : k === "category"
                            ? strings(data.categories)
                            : k === "milestone"
                              ? strings(data.milestones)
                              : k === "status" && action === "respond"
                                ? strings(["In Process", "Lost"])
                                : null;
                const type =
                  "date visit scheduled actual validity decision start expected required_date planned proposed completion"
                    .split(" ")
                    .includes(k)
                    ? "date"
                    : ["quantity", "amount", "age_years", "percent"].includes(k)
                      ? "number"
                      : k === "file"
                        ? "file"
                        : "text";
                const required = !(
                  "remarks pending defects corrections repairs modernization customer_remarks acknowledgement"
                    .split(" ")
                    .includes(k) ||
                  (k === "actual" && action === "progress") ||
                  (k === "reason" &&
                    action === "respond" &&
                    draft.status !== "Lost")
                );
                const props = {
                  name: k,
                  min: k === "percent" ? 0 : undefined,
                  max: k === "percent" ? 99 : undefined,
                  required,
                  value: draft[k] ?? "",
                  onChange: (e: { target: { value: string } }) => {
                    const v = e.target.value,
                      next = { ...draft, [k]: v };
                    if (i >= 0) {
                      for (const child of chain.slice(i + 1))
                        delete next[child];
                      delete next.engineer;
                      const x = o.lifts.find(
                        (x) => k === "lift" && String(x.id) === v,
                      );
                      next.contact = String(x?.contact || "");
                      next.lift_number = String(x?.number || "");
                    }
                    edit(next);
                  },
                };
                return (
                  <label key={k} className="capitalize">
                    {k.replaceAll("_", " ")}
                    {required ? " *" : ""}
                    {opts ? (
                      <select {...props}>
                        <option value="">Select…</option>
                        {opts}
                      </select>
                    ) : type === "file" ? (
                      <input
                        name="file"
                        type="file"
                        required
                        accept="image/png,image/jpeg"
                      />
                    ) : (
                      <input
                        type={type}
                        step={
                          k === "quantity"
                            ? ".001"
                            : k === "amount"
                              ? ".01"
                              : undefined
                        }
                        {...props}
                      />
                    )}
                  </label>
                );
              })}
            <div className="col-span-full">
              {alert}
              <button type="submit" disabled={busy}>
                {busy ? "Saving…" : "Save"}
              </button>{" "}
              <button
                className="light"
                disabled={busy}
                type="button"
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
