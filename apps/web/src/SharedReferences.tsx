import { useState, useEffect } from "react";
import { api } from "./main";
type Rows = Record<string, { id: number; name: string; code: string }[]>;
export function SharedReferences() {
  const [data, set] = useState<Rows>(),
    [error, warn] = useState(""),
    [view, show] = useState("Lift"),
    [q, search] = useState(""),
    [page, go] = useState(1);
  useEffect(() => {
    api<Rows>("references")
      .then(set)
      .catch((e) => warn(e.message));
  }, []);
  if (!data) return <p>{error || "Loading shared records…"}</p>;
  const rows = data[view].filter((x) =>
    (x.name + " " + x.code).toLowerCase().includes(q.toLowerCase()),
  );
  return (
    <>
      <h1>Shared references</h1>
      <p>
        Read-only records for your authorized branches. Edit permissions are
        managed separately.
      </p>
      <div className="filters">
        <select
          aria-label="Reference type"
          value={view}
          onChange={(e) => {
            show(e.target.value);
            go(1);
            search("");
          }}
        >
          {Object.keys(data).map((x) => (
            <option key={x}>{x}</option>
          ))}
        </select>
        <input
          placeholder="Search by name or code"
          value={q}
          onChange={(e) => {
            search(e.target.value);
            go(1);
          }}
        />
      </div>
      <article>
        <h2>
          {view} · {rows.length}
        </h2>
        {!rows.length ? (
          <p>No matching active records.</p>
        ) : (
          <table>
            <thead>
              <tr>
                <th>Code</th>
                <th>Name</th>
              </tr>
            </thead>
            <tbody>
              {rows.slice((page - 1) * 10, page * 10).map((x) => (
                <tr key={x.id}>
                  <td>{x.code}</td>
                  <td>{x.name}</td>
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
            disabled={page * 10 >= rows.length}
            onClick={() => go(page + 1)}
          >
            Next
          </button>
        </div>
      </article>
    </>
  );
}
