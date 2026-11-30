"use client";

import { useState } from "react";

type Batch = { id: string; format: string; created_at: string; records: number };
type SourceLine = { text: string; page?: number | null; column?: number; line?: number;
  latex_source?: string };
export type ImportSource = SourceLine & {
  heading?: SourceLine; group?: SourceLine; segments?: SourceLine[]; warnings?: string[];
  extraction?: { schema: string; model: string };
};
type Entry = {
  position: number;
  source: ImportSource;
  record: { id: string; title: string; text: string; state: string; revision: number;
    organization?: string | null; started_on?: string | null; ended_on?: string | null };
  suggestions: { kind: string; id: string; title: string }[];
};
type Detail = { id: string; entries: Entry[] };
type Decision = "verify" | "retire" | "edit";
type Request = (path: string, method?: string, body?: unknown) => Promise<unknown>;

export default function ImportReview({ request, onSaved }: {
  request: Request; onSaved: () => Promise<void>;
}) {
  const [batches, setBatches] = useState<Batch[] | null>(null);
  const [offset, setOffset] = useState(0);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [decisions, setDecisions] = useState<Record<string, Decision>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError("");
    try { await action(); }
    catch (failure) { setError(failure instanceof Error ? failure.message : "Request failed."); }
    finally { setBusy(false); }
  }

  async function list(position: number) {
    setBatches(await request("imports/batches?offset=" + position) as Batch[]);
    setOffset(position);
  }

  async function open(id: string) {
    setDetail(await request("imports/batches/" + id) as Detail);
    setDecisions({});
  }

  return <section className="mb-6 rounded-xl border border-[#c8d5cc] bg-white p-5"
    aria-labelledby="import-review">
    <div className="flex flex-wrap justify-between gap-2">
      <h2 id="import-review" className="text-xl font-semibold">Import review</h2>
      <button type="button" disabled={busy} className="underline" onClick={() => void run(() => list(0))}>
        Load import batches
      </button>
    </div>
    {error && <p role="alert" className="mt-2 text-red-800">{error}</p>}
    {batches?.length === 0 && <p className="mt-2">No imports on this page.</p>}
    <ul className="divide-y">
      {batches?.map((batch) => <li key={batch.id} className="py-2">
        <button type="button" disabled={busy} className="text-left underline"
          onClick={() => void run(() => open(batch.id))}>
          {batch.format.toUpperCase()} · {new Date(batch.created_at).toLocaleString()} · {batch.records} records
        </button>
      </li>)}
    </ul>
    <div className="flex gap-4">
      {offset > 0 && <button type="button" disabled={busy} className="underline"
        onClick={() => void run(() => list(offset - 25))}>Previous imports</button>}
      {batches?.length === 25 && <button type="button" disabled={busy} className="underline"
        onClick={() => void run(() => list(offset + 25))}>More imports</button>}
    </div>
    {detail && <form className="mt-3 space-y-3" onSubmit={(event) => {
      event.preventDefault();
      const form = new FormData(event.currentTarget);
      void run(async () => {
        const changes = detail.entries.filter(({ record }) => decisions[record.id])
          .map(({ record }) => {
            const action = decisions[record.id];
            const value = (field: string) => String(form.get(record.id + "-" + field) ?? "").trim();
            const correction = {
              title: value("title"), text: value("text"), organization: value("organization") || null,
              started_on: value("started_on") || null, ended_on: value("ended_on") || null,
            };
            const changed = Object.entries(correction).some(([key, next]) =>
              (record[key as keyof typeof correction] ?? null) !== next,
            );
            return { record_id: record.id, revision: record.revision, action,
              ...(action === "edit" || (action === "verify" && changed) ? { correction } : {}) };
          });
        await request("imports/batches/" + detail.id + "/review", "POST", { decisions: changes });
        await Promise.all([onSaved(), open(detail.id)]);
      });
    }}>
      {detail.entries.map(({ source, record, position, suggestions }) => <fieldset key={record.id + ":" + record.revision}
        className="rounded border p-3">
        <legend className="px-1 font-semibold">{record.title} · {record.state}</legend>
        <div className="grid gap-3 sm:grid-cols-2">
          <div><h3 className="font-semibold">Original segment {position}
            {source.page != null && " · page " + source.page}
            {source.column && " · column " + source.column}</h3>
            {source.heading && <p className="text-sm">Section · {source.heading.text}</p>}
            {source.group && <p className="text-sm break-words">Group · {source.group.latex_source ?? source.group.text}</p>}
            <p className="whitespace-pre-wrap break-words">{(source.segments ?? [source])
              .map((line) => line.latex_source ?? line.text).join("\n")}</p>
            {source.warnings?.map((warning) => <p key={warning} className="mt-1 text-sm">{warning}</p>)}</div>
          <div><h3 className="font-semibold">Current record</h3>
            {source.extraction && <p className="text-sm">AI-selected source evidence · {source.extraction.model}</p>}
            {record.organization && <p className="text-sm">{record.organization}</p>}
            {(record.started_on || record.ended_on) && <p className="text-sm">{
              [record.started_on, record.ended_on].filter(Boolean).join(" to ")
            }</p>}
            <p className="whitespace-pre-wrap break-words">{record.text}</p></div>
        </div>
        {record.state === "draft" && <details className="mt-2">
          <summary>Edit draft fields</summary>
          <div className="mt-2 grid gap-2 sm:grid-cols-2">
            {(["title", "organization", "started_on", "ended_on"] as const).map((field, index) =>
              <label key={field} className="block">
                {["Draft title", "Organization", "Start date", "End date"][index]}
                <input className="block w-full rounded border p-1" name={record.id + "-" + field}
                  type={index >= 2 ? "date" : "text"} maxLength={200}
                  defaultValue={record[field] ?? ""} disabled={busy} />
              </label>)}
          </div>
          <label className="mt-2 block">Draft wording
            <textarea className="block w-full rounded border p-1" name={record.id + "-text"}
              rows={3} maxLength={16000} defaultValue={record.text} disabled={busy} />
          </label>
        </details>}
        {suggestions.length > 0 && <ul className="mt-2 text-sm">
          {suggestions.map((item) => <li key={item.kind + item.id}>
            {item.kind === "duplicate" ? "Possible duplicate" : "Check dates"} · {item.title}
          </li>)}
        </ul>}
        {record.state === "draft" && <label className="mt-2 block">
          Decision{" "}
          <select value={decisions[record.id] ?? ""} disabled={busy} onChange={(event) => {
            const value = event.target.value as Decision | "";
            setDecisions((previous) => {
              const updated = { ...previous };
              if (value) updated[record.id] = value;
              else delete updated[record.id];
              return updated;
            });
          }}>
            <option value="">Keep as draft</option>
            <option value="edit">Save edits as draft</option>
            <option value="verify">Verify</option>
            <option value="retire">Reject draft</option>
          </select>
        </label>}
      </fieldset>)}
      <button className="underline" disabled={busy || !Object.keys(decisions).length}>
        Apply selected decisions
      </button>
    </form>}
  </section>;
}
