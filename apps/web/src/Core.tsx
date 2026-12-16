import { useState, useEffect } from "react";
import { api } from "./main";
import { grid } from "./Sales";
import { displayDate } from "./WorkflowTracker";
export const coreNav: Record<string, string> = {
  field: "Field service",
  operations: "Operations",
  overview: "Management",
  inbox: "Notifications",
  amc: "AMC management",
  accounts: "Payment confirmation",
  leave: "HR & leave",
};
type Values = Record<string, string>;
type Option = {
  id: number | string;
  name: string;
  branch?: number;
  department?: number;
  lift?: number;
};
type Row = {
  id: number | string;
  version: number;
  values: Values;
  extra: Values;
  groups: Record<string, Values[]>;
  actions: string[];
  file?: string;
};
type Data = {
  metrics: Record<string, number>;
  view: string;
  rows: Row[];
  states: string[];
  forms: Values;
  buttons: string[];
  options: Record<string, Option[]>;
  today: string;
  count: number;
  export: boolean;
};
const labels: Values = {
  date: "Date",
  owner: "Assigned employee",
  kind: "AMC type",
  installation: "Installation and Sales job",
  validity: "Valid through",
  decision: "Customer decision date",
  end: "End date",
  start: "Start date",
  proof: "Payment proof (JPEG or PNG)",
  mode: "Payment mode",
  reference: "Transaction reference",
  employee: "Employee",
  days: "Requested days",
  deduct: "Balance deduction",
  balance: "Available days",
  type: "Leave type",
  policy: "Policy notes",
  check_reference: "Reference review",
  check_proof: "Proof review",
};
const dates = [
  "date",
  "start",
  "end",
  "validity",
  "decision",
  "due",
  "expected",
];
export function Core({ area }: { area: string }) {
  const [data, set] = useState<Data>(),
    [item, open] = useState<Row>(),
    [view, show] = useState(""),
    [action, form] = useState(""),
    [draft, edit] = useState<Values>({}),
    [q, search] = useState(""),
    [from, setFrom] = useState(""),
    [to, setTo] = useState(""),
    [facets, setFacets] = useState<Values>({}),
    [month, setMonth] = useState(""),
    [status, filter] = useState(""),
    [page, go] = useState(1),
    [tick, reload] = useState(0),
    [busy, lock] = useState(false),
    [error, warn] = useState(""),
    [notice, say] = useState(""),
    [loading, wait] = useState(true);
  const query = new URLSearchParams({
      view,
      q,
      month,
      ...facets,
      from,
      to,
      status,
      page: String(page),
    }).toString(),
    base = "core/" + area;
  useEffect(() => {
    let live = true;
    wait(true);
    const timer = setTimeout(
      () =>
        api<Data>(base + "?" + query)
          .then((d) => {
            if (live) set(d);
          })
          .catch((e) => {
            if (live) warn(e.message);
          })
          .finally(() => {
            if (live) wait(false);
          }),
      150,
    );
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [query, tick, base]);
  if (!data) return <p>{error || "Loading…"}</p>;
  function begin(a: string) {
    warn("");
    form(a);
    edit(a.startsWith("Edit") || a === "Resubmit" ? { ...item?.extra } : {});
  }
  const err = error && (
    <p role="alert" className="bg-red-50 text-red-900 p-3">
      {error}
    </p>
  );
  const o = data.options,
    branch = Number(
      item?.extra.branch ||
        o.agreement?.find((x) => String(x.id) === draft.agreement)?.branch ||
        o.contract?.find((x) => String(x.id) === draft.contract)?.branch ||
        o.lift?.find((x) => String(x.id) === draft.lift)?.branch,
    );
  return (
    <>
      <h1>{coreNav[area]}</h1>
      <p>
        {area === "field"
          ? "Maintenance plans await approval and verified payment. Four slots per person per day. No GPS tracking."
          : area === "operations"
            ? "Planning and availability only. Approval, issue, dispatch and release are disabled."
            : area === "overview"
              ? "Live operational queues. No approval actions."
              : area === "inbox"
                ? "Private in-app delivery. External messaging disabled."
                : area === "amc"
                  ? "Contract preparation only. Reminders are internal. Use Field service for draft scheduling. Activation is blocked."
                  : area === "accounts"
                    ? "Review references and proof only. OD-07 blocks final decisions, balance changes and release."
                    : "Requests go to the reporting manager, then HR. HR must configure a balance before verification."}
      </p>
      <div className="filters">
        {data.buttons.map((a) => (
          <button key={a} onClick={() => begin(a)}>
            {a}
          </button>
        ))}
        <input
          type="search"
          placeholder="Search records"
          value={q}
          onChange={(e) => {
            search(e.target.value);
            go(1);
          }}
        />
        {[
          "field",
          "operations",
          "amc",
          "leave",
          "inbox",
          "accounts",
          "overview",
        ].includes(area) && (
          <>
            {" "}
            <label>
              Month
              <input
                type="month"
                value={month}
                onChange={(e) => {
                  setMonth(e.target.value);
                  go(1);
                }}
              />
            </label>
            <label>
              From
              <input
                type="date"
                value={from}
                onChange={(e) => {
                  setFrom(e.target.value);
                  go(1);
                }}
              />
            </label>
            <label>
              To
              <input
                type="date"
                value={to}
                onChange={(e) => {
                  setTo(e.target.value);
                  go(1);
                }}
              />
            </label>
          </>
        )}
        <details>
          <summary>Report filters</summary>
          <div className="flex flex-wrap gap-2">
            {["employee", "department", "customer", "project", "job"].map(
              (k) => (
                <label key={k} className="capitalize">
                  {k === "job" ? "Job or reference" : k}
                  <input
                    value={facets[k] || ""}
                    onChange={(e) => {
                      setFacets({ ...facets, [k]: e.target.value });
                      go(1);
                    }}
                  />
                </label>
              ),
            )}
          </div>
          <small>
            Filters match the selected register’s fields. Reset to clear all.
          </small>
        </details>
        <select
          aria-label="Status"
          value={status}
          onChange={(e) => {
            filter(e.target.value);
            go(1);
          }}
        >
          <option value="">All statuses</option>
          {data.states.map((s) => (
            <option key={s}>{s}</option>
          ))}
        </select>
        <button
          className="light"
          onClick={() => {
            filter("");
            setMonth("");
            setFacets({});
            setFrom("");
            setTo("");
            search("");
            show("");
            go(1);
            warn("");
            say("");
          }}
        >
          Reset
        </button>
        {data.export &&
          ["pdf", "xlsx"].map((k) => (
            <a
              key={k}
              className="underline"
              download
              href={"/api/v1/" + base + "?" + query + "&download=" + k}
            >
              {k.toUpperCase()}
            </a>
          ))}
      </div>
      <div className="grid gap-3 my-4 grid-cols-2 lg:grid-cols-4">
        {Object.entries(data.metrics).map(([k, v]) => (
          <button
            key={k}
            className={data.view === k ? "" : "light"}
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
      {notice && (
        <p role="status" className="bg-green-50 p-3">
          {notice}
        </p>
      )}
      {!action && err}
      <article className="overflow-x-auto">
        <h2>
          {data.view} · {data.count}
        </h2>
        {loading ? (
          <p>Loading…</p>
        ) : !data.rows.length ? (
          <p>
            No matching records. Reset the filters or select another register.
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
              {data.rows.map((r, i) => (
                <tr key={i}>
                  {Object.entries(r.values).map(([k, v]) => (
                    <td key={k}>
                      {k === "Status" ? (
                        <span className="badge">{v}</span>
                      ) : (
                        displayDate(v ?? "—")
                      )}
                    </td>
                  ))}
                  <td>
                    <button
                      onClick={() => {
                        open(r);
                        say("");
                      }}
                    >
                      Open
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <div className="filters">
          <button disabled={page <= 1} onClick={() => go(page - 1)}>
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
              <button onClick={() => open(undefined)}>Close</button>
              {item.actions.map((a) => (
                <button key={a} onClick={() => begin(a)}>
                  {a}
                </button>
              ))}
              {item.file && (
                <a
                  className="underline"
                  download
                  href={
                    "/api/v1/" +
                    base +
                    "/proof/" +
                    encodeURIComponent(item.file)
                  }
                >
                  Download evidence
                </a>
              )}
            </div>
            {grid({
              ...item.values,
              ...Object.fromEntries(
                Object.entries(item.extra).filter(
                  ([k]) =>
                    ![
                      "branch",
                      "department",
                      "owner",
                      "employee",
                      "manager",
                      "type_id",
                    ].includes(k),
                ),
              ),
            })}
            {Object.entries(item.groups).map(
              ([k, rows]) =>
                rows.length > 0 && (
                  <section key={k}>
                    <h2>{k}</h2>
                    {rows.map((r, i) => (
                      <div key={i} className="border-b py-2">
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
              const f = new FormData(e.currentTarget);
              if (
                !e.currentTarget.querySelector<HTMLInputElement>(
                  "input[type=file]",
                )?.files?.length
              )
                f.delete("proof");
              f.set("action", action);
              if (item) {
                f.set("id", String(item.id));
                f.set("version", String(item.version));
              }
              try {
                const result = await api<{ code: string }>(base, f);
                say(action + " saved · " + result.code);
                begin("");
                open(undefined);
                reload(tick + 1);
              } catch (e) {
                warn((e as Error).message);
              } finally {
                lock(false);
              }
            }}
          >
            <h2>{action}</h2>
            {data.forms[action]
              .split(" ")
              .filter(Boolean)
              .map((field) => {
                const k = field.replace("?", ""),
                  required = !field.endsWith("?");
                let opts = o[k];
                if (
                  opts &&
                  ["technician", "partner", "material", "responsible"].includes(
                    k,
                  )
                )
                  opts = opts.filter(
                    (x) =>
                      x.branch === branch &&
                      (k !== "partner" || String(x.id) !== draft.technician),
                  );
                if (opts && k === "installation")
                  opts = opts.filter((x) => String(x.lift) === draft.lift);
                if (opts && ["kind", "frequency", "owner"].includes(k))
                  opts = opts.filter(
                    (x) =>
                      x.branch === branch &&
                      (!item || x.department === Number(item.extra.department)),
                  );
                const props = {
                  name: k,
                  required,
                  value:
                    draft[k] ??
                    (["date", "decision", "start"].includes(k)
                      ? data.today
                      : ""),
                  onChange: (e: { target: { value: string } }) =>
                    edit({
                      ...draft,
                      [k]: e.target.value,
                      ...(["lift", "contract", "agreement"].includes(k)
                        ? {
                            installation: "",
                            owner: "",
                            frequency: "",
                            technician: "",
                            partner: "",
                          }
                        : k === "technician"
                          ? { partner: "" }
                          : {}),
                    }),
                };
                return (
                  <label key={k} className="capitalize">
                    {k === "proof" && area === "field"
                      ? "Evidence (JPEG or PNG)"
                      : labels[k] || k.replaceAll("_", " ")}
                    {required ? " *" : ""}
                    {opts ? (
                      <select {...props}>
                        <option value="">Select…</option>
                        {opts.map((x) => (
                          <option key={x.id} value={x.id}>
                            {x.name}
                          </option>
                        ))}
                      </select>
                    ) : k === "proof" ? (
                      <input
                        name={k}
                        type="file"
                        accept="image/png,image/jpeg"
                        required={required}
                      />
                    ) : (
                      <input
                        {...props}
                        type={
                          k === "scheduled"
                            ? "time"
                            : k === "planned"
                              ? "date"
                              : dates.includes(k)
                                ? "date"
                                : [
                                      "amount",
                                      "balance",
                                      "days",
                                      "deduct",
                                    ].includes(k)
                                  ? "number"
                                  : "text"
                        }
                        step="any"
                      />
                    )}
                  </label>
                );
              })}
            <div className="col-span-full">
              {err}
              <button disabled={busy} type="submit">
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
