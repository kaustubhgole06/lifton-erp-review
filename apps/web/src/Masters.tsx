import { useState, useEffect } from "react";
import { api } from "./main";

type Field = {
  name: string;
  required: boolean;
  initial: string | boolean;
  kind: string;
  options: [string | number, string][];
};
type Row = Record<string, string | number | boolean | null>;
type Listing = { fields: Field[]; rows: Row[]; count: number };
type DetailProps = {
  kind: string;
  id: number;
  fields?: Field[];
  grants: string[];
  close: () => void;
};
const pretty = (s: string) => s.replace(/[_-]/g, " ");
const show = (v: Row[string], f?: Field) =>
  f?.options.find(([id]) => id === v)?.[1] ??
  (typeof v === "boolean" ? (v ? "Yes" : "No") : v || "—");

export function Detail({ kind, id, fields = [], grants, close }: DetailProps) {
  const [row, set] = useState<Row>(),
    [events, history] = useState<Row[]>([]),
    [files, list] = useState<Row[]>([]),
    [err, error] = useState(""),
    [rev, reload] = useState(0),
    [busy, lock] = useState(false);
  const path = kind + "/" + id,
    allowed = ["employees", "lifts", "contractors"].includes(kind);
  useEffect(() => {
    let alive = true;
    Promise.all([
      api<Row>((kind === "employees" ? "" : "masters/") + path),
      api<Row[]>("activity/" + path),
      allowed && grants.includes("documents.download")
        ? api<Row[]>("files/" + path)
        : Promise.resolve([]),
    ])
      .then(([item, ev, docs]) => {
        if (alive) {
          set(item);
          history(ev);
          list(docs);
        }
      })
      .catch((e) => error(e.message));
    return () => {
      alive = false;
    };
  }, [path, rev, allowed, grants, kind]);
  return (
    <div className="overlay">
      <form
        className="master-dialog"
        onSubmit={async (e) => {
          e.preventDefault();
          const form = e.currentTarget;
          lock(true);
          error("");
          try {
            await api("files/" + path, new FormData(form));
            form.reset();
            reload((x) => x + 1);
          } catch (ex) {
            error((ex as Error).message);
          } finally {
            lock(false);
          }
        }}
      >
        <div className="flex items-center justify-between">
          <h2>{row?.name || row?.username || "Details"}</h2>
          <button type="button" className="light" onClick={close}>
            Close
          </button>
        </div>
        {row ? (
          <dl className="record-grid">
            {Object.entries(row)
              .filter(([n]) => !["locked", "id"].includes(n))
              .map(([n, v]) => (
                <div key={n}>
                  <dt>{pretty(n)}</dt>
                  <dd>
                    {show(
                      v,
                      fields.find((f) => f.name === n),
                    )}
                  </dd>
                </div>
              ))}
          </dl>
        ) : (
          !err && "Loading…"
        )}
        {files.some((d) => d.category === "Photo") && (
          <img
            className="rounded-lg object-cover size-24"
            alt="Employee portrait"
            src={
              "/api/v1/files/" +
              path +
              "/" +
              files.find((d) => d.category === "Photo")?.id
            }
          />
        )}
        {files.map((d) => (
          <a
            key={String(d.id)}
            download
            href={"/api/v1/files/" + path + "/" + d.id}
          >
            {d.category} {d.hint ? "•••• " + d.hint : ""} · Download #{d.id}
          </a>
        ))}
        {allowed && grants.includes("documents.upload") && (
          <>
            <h2>Private attachments</h2>
            <label>
              Category
              <select name="category">
                {(kind === "employees"
                  ? ["Photo", "Aadhaar", "PAN", "Other"]
                  : ["Other"]
                ).map((n) => (
                  <option key={n}>{n}</option>
                ))}
              </select>
            </label>
            <label>
              Final four characters only (optional)
              <input name="hint" maxLength={4} pattern="[a-zA-Z0-9]{4}" />
            </label>
            <label>
              Synthetic JPEG or PNG · up to 5 MiB
              <input
                required
                name="file"
                type="file"
                accept="image/png,image/jpeg"
              />
            </label>
            <button disabled={busy}>Upload</button>
          </>
        )}
        {err && <p role="alert">{err}</p>}
        <h2>Activity history</h2>
        {!events.length && "No recorded activity"}
        {events.map((x, i) => (
          <div key={i}>
            {x.action} · {x.actor__username} ·{" "}
            {new Date(String(x.at)).toLocaleString()}
          </div>
        ))}
      </form>
    </div>
  );
}

export function Masters({
  kind,
  grants,
  refresh,
}: {
  kind: string;
  grants: string[];
  refresh: () => Promise<void>;
}) {
  const [data, set] = useState<Listing>(),
    [page, go] = useState(1),
    [q, search] = useState(""),
    [active, filter] = useState(""),
    [editing, edit] = useState<Row>(),
    [id, view] = useState(0),
    [rev, reload] = useState(0),
    [err, error] = useState(""),
    [busy, lock] = useState(false);
  const path = "masters/" + kind,
    can = (a: string) => grants.includes(kind + "." + a);
  useEffect(() => {
    let alive = true;
    set(undefined);
    error("");
    const timer = setTimeout(
      () =>
        api<Listing>(
          path + "?" + new URLSearchParams({ q, page: String(page), active }),
        )
          .then((d) => {
            if (alive) set(d);
          })
          .catch((e) => {
            if (alive) error(e.message);
          }),
      160,
    );
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [path, page, q, active, rev]);
  async function save(body: object, pk?: number, archive = false) {
    lock(true);
    error("");
    try {
      await api(
        path + (pk ? "/" + pk : ""),
        body,
        archive ? "DELETE" : pk ? "PATCH" : "POST",
      );
      edit(undefined);
      go(1);
      reload((x) => x + 1);
      await refresh();
    } catch (ex) {
      error((ex as Error).message);
    } finally {
      lock(false);
    }
  }
  const alert = err && <p role="alert">{err}</p>;
  return (
    <>
      <div className="flex justify-between items-center">
        <h1 className="capitalize">{pretty(kind)}</h1>
        {can("create") && (
          <button disabled={!data} onClick={() => edit({})}>
            Add record
          </button>
        )}
      </div>
      <article>
        <div className="filters">
          <input
            aria-label="Search"
            placeholder="Search records"
            value={q}
            onChange={(e) => {
              search(e.target.value);
              go(1);
            }}
          />
          <select
            aria-label="Active status"
            value={active}
            onChange={(e) => {
              filter(e.target.value);
              go(1);
            }}
          >
            <option value="">All records</option>
            <option value="true">Active</option>
            <option value="false">Inactive</option>
          </select>
        </div>
        {!editing && alert}
        {!data ? (
          !err && "Loading…"
        ) : !data.count ? (
          "No matching records"
        ) : (
          <div className="overflow-auto">
            <table>
              <thead>
                <tr>
                  <th>Code</th>
                  <th>Name</th>
                  <th>Status</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {data.rows.map((x) => (
                  <tr key={String(x.id)}>
                    <td>{x.code}</td>
                    <td>
                      <b>{x.name}</b>
                    </td>
                    <td>
                      <span className={x.active ? "badge" : ""}>
                        {x.active ? "Active" : "Inactive"}
                      </span>
                    </td>
                    <td className="flex gap-2">
                      <button
                        className="light"
                        onClick={() => view(Number(x.id))}
                      >
                        Details
                      </button>
                      {can("edit") && (
                        <button className="light" onClick={() => edit(x)}>
                          Edit
                        </button>
                      )}
                      {can("delete") && x.active && (
                        <button
                          className="light"
                          disabled={busy}
                          onClick={() =>
                            confirm(
                              "Deactivate this record and retain history?",
                            ) && save({}, Number(x.id), true)
                          }
                        >
                          Deactivate
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="flex items-center gap-2 pt-4">
          {data?.count} records · Page {page}
          <button
            className="light ml-auto"
            disabled={page === 1}
            onClick={() => go(page - 1)}
          >
            Previous
          </button>
          <button
            className="light"
            disabled={(data?.count || 0) <= page * 10}
            onClick={() => go(page + 1)}
          >
            Next
          </button>
        </div>
      </article>
      {editing && data && (
        <div className="overlay">
          <form
            className="master-dialog"
            onSubmit={(e) => {
              e.preventDefault();
              const f = new FormData(e.currentTarget);
              const values = Object.fromEntries(
                data.fields.map((x) => [
                  x.name,
                  x.kind === "checkbox"
                    ? f.has(x.name)
                    : f.get(x.name) ||
                      (["select", "date"].includes(x.kind) ? null : ""),
                ]),
              );
              save(values, Number(editing.id));
            }}
          >
            <h2>
              {editing.id ? "Edit" : "Add"} · {pretty(kind)}
            </h2>
            {data.fields.map((f) => {
              const v = editing[f.name] ?? f.initial;
              return (
                <label key={f.name} className="capitalize">
                  {pretty(f.name)}{" "}
                  {f.required && f.kind !== "checkbox" ? "*" : ""}
                  {editing.id &&
                  [
                    "branch",
                    "department",
                    "customer",
                    "project",
                    "site",
                  ].includes(f.name) ? (
                    <>
                      <input type="hidden" name={f.name} value={String(v)} />
                      <p>{show(editing[f.name], f)} · fixed</p>
                    </>
                  ) : f.kind === "select" ? (
                    <select
                      name={f.name}
                      required={f.required}
                      defaultValue={String(v ?? "")}
                    >
                      <option value="">Select</option>
                      {f.options.map(([value, n]) => (
                        <option key={value} value={value}>
                          {n}
                        </option>
                      ))}
                    </select>
                  ) : f.kind === "checkbox" ? (
                    <input name={f.name} type="checkbox" defaultChecked={!!v} />
                  ) : (
                    <input
                      name={f.name}
                      required={f.required}
                      type={f.kind}
                      defaultValue={String(v ?? "")}
                      readOnly={
                        !!editing.id &&
                        [
                          "code",
                          "branch",
                          "department",
                          "customer",
                          "project",
                          "site",
                        ].includes(f.name)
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
      {id > 0 && (
        <Detail
          id={id}
          kind={kind}
          grants={grants}
          fields={data?.fields}
          close={() => view(0)}
        />
      )}
    </>
  );
}
