export type WorkflowStage = {
  name: string;
  restrictions: string[];
  update: null | {
    owner: string;
    planned: string;
    actual?: string;
    expected?: string;
    finished?: string;
    percent: number;
    status: string;
    blocking_reason?: string;
    created: string;
  };
};
const dateFormat = new Intl.DateTimeFormat("en-IN", {
  day: "2-digit",
  month: "short",
  year: "numeric",
  timeZone: "Asia/Kolkata",
});
const timeFormat = new Intl.DateTimeFormat("en-IN", {
  hour: "2-digit",
  minute: "2-digit",
  hour12: true,
  timeZone: "Asia/Kolkata",
});
export function displayDate(value: unknown) {
  if (
    typeof value !== "string" ||
    !/^\d{4}-\d\d-\d\d(T\d\d:\d\d:.*)?$/.test(value)
  )
    return String(value);
  const d = new Date(value);
  if (Number.isNaN(d.valueOf())) return value;
  return (
    dateFormat.format(d) +
    (value.includes("T") ? " · " + timeFormat.format(d) + " IST" : "")
  );
}
export function WorkflowTracker({
  stages,
  onUpdate,
  title = "Workflow progress",
}: {
  stages: WorkflowStage[];
  onUpdate?: (name: string) => void;
  title?: string;
}) {
  return (
    <section className="my-5" aria-label={title}>
      <h2>{title}</h2>
      <div className="grid gap-3 lg:grid-cols-2">
        {stages.map(({ name, update: u, restrictions }) => (
          <div
            key={restrictions[0] + name}
            className="rounded-xl border border-slate-200 p-4 bg-slate-50"
            data-stage={name}
          >
            <div className="flex justify-between items-center gap-2">
              <strong>{name}</strong>
              <span className="badge">{u?.status ?? "No update"}</span>
            </div>
            {u ? (
              <div className="flex gap-3 items-center my-3">
                <progress
                  className="w-full accent-blue-800"
                  aria-label={name}
                  value={u.percent}
                  max={100}
                />
                <strong>{u.percent}% reported</strong>
              </div>
            ) : (
              <p className="my-3 text-slate-500">Progress unreported</p>
            )}
            {u?.expected && (
              <p className="text-amber-900">
                Reported only · execution unverified.{" "}
                {u.percent === 100 ? "100% does not complete this stage." : ""}
              </p>
            )}
            <dl className="grid grid-cols-[auto_1fr] gap-x-4 text-sm">
              <dt>Responsible</dt>
              <dd>{u?.owner ?? "Unassigned"}</dd>
              <dt>Planned date</dt>
              <dd>{u?.planned ? displayDate(u.planned) : "—"}</dd>
              {u?.expected && (
                <>
                  <dt>Planned finish</dt>
                  <dd>{displayDate(u.expected)}</dd>
                </>
              )}
              <dt>Actual date</dt>
              <dd>{u?.actual ? displayDate(u.actual) : "—"}</dd>
              {u && (
                <>
                  {u.expected && (
                    <>
                      <dt>Reported finish</dt>
                      <dd>{u.finished ? displayDate(u.finished) : "—"}</dd>
                    </>
                  )}
                  <dt>Updated</dt>
                  <dd>{displayDate(u.created)}</dd>
                </>
              )}
            </dl>
            {u?.blocking_reason && (
              <p className="text-red-800 break-words mt-2">
                <strong>Reported blocker · </strong>
                {u.blocking_reason}
              </p>
            )}
            {restrictions.map((r, i) => (
              <p key={i} className="text-amber-900 text-sm my-2">
                {r}
              </p>
            ))}
            {onUpdate && (
              <button className="light" onClick={() => onUpdate(name)}>
                Log update
              </button>
            )}
          </div>
        ))}
      </div>
    </section>
  );
}
