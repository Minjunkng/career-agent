"use client";

import { useState } from "react";

type Status = {
  profile_revision: number;
  retention: { revision: number; source_days: number | null; last_prune_at: string | null };
  counts: { records: number; imports: number; resumes: number; applications: number; sources: number };
};

const confirmation = "DELETE WORKSPACE DATA";

export default function WorkspacePrivacy({ request, busy, run, onErased }: {
  request: (path: string, method?: string, body?: unknown) => Promise<unknown>;
  busy: boolean;
  run: (action: () => Promise<void>, message?: string) => Promise<void>;
  onErased: () => void;
}) {
  const [status, setStatus] = useState<Status | null>(null);
  const [phrase, setPhrase] = useState("");

  return <section id="workspace-privacy" className="mb-6 rounded-xl border border-[#c8d5cc] bg-white p-5"
    aria-labelledby="workspace-privacy-heading">
    <h2 id="workspace-privacy-heading" className="text-xl font-semibold">Workspace privacy</h2>
    <button className="mt-2 underline" type="button" disabled={busy} onClick={() => void run(async () => {
      setPhrase("");
      setStatus(await request("privacy") as Status);
    })}>{status ? "Reload privacy settings" : "Load privacy settings"}</button>
    {status && <>
      <form key={status.retention.revision} className="my-4 space-y-2" onSubmit={(event) => {
        event.preventDefault();
        const value = String(new FormData(event.currentTarget).get("source_days"));
        void run(async () => {
          const retention = await request("privacy/retention", "PUT", {
            revision: status.retention.revision, source_days: value === "" ? null : Number(value),
          }) as Status["retention"];
          setStatus({ ...status, retention });
        }, "Retention settings saved.");
      }}>
        <label className="block">Retain import originals (days from import)
          <input className="ml-2 w-24 rounded border px-2 py-1" type="number" name="source_days"
            min={1} max={3650} defaultValue={status.retention.source_days ?? ""} />
        </label>
        <p className="text-sm">
          Leave blank to keep originals indefinitely. Scheduled cleanup removes reviewed import
          originals by age and keeps career records, record history, and imports awaiting review.
        </p>
        {status.retention.last_prune_at && <p className="text-sm">Last cleanup check {
          new Date(status.retention.last_prune_at).toLocaleString()
        }</p>}
        <button className="underline" disabled={busy}>Save import retention</button>
      </form>
      <form className="space-y-2 border-t pt-4" onSubmit={(event) => {
        event.preventDefault();
        if (phrase !== confirmation) return;
        void run(async () => {
          await request("privacy/erase", "POST", {
            profile_revision: status.profile_revision, confirmation: phrase,
          });
          onErased();
        }, "Workspace data deleted and submission paused. Sign in to start again.");
      }}>
        <h3 className="font-semibold">Delete workspace data</h3>
        <p>Delete the profile, career records and history, imports, generated documents,
          applications and receipts, job sources, job history, and queued work from the active database.</p>
        <p className="text-sm">{status.counts.records} career records · {status.counts.imports} imports · {
          status.counts.resumes} résumés · {status.counts.applications} applications · {status.counts.sources} sources</p>
        <p className="text-sm">Backups, downloads, and data already sent to external services
          require separate removal. Sign-in and AI usage totals are retained.</p>
        <label className="block">Type <strong>{confirmation}</strong> to confirm
          <input className="mt-1 block w-full max-w-sm rounded border px-2 py-1"
            autoComplete="off" value={phrase} onChange={(event) => setPhrase(event.target.value)} />
        </label>
        <button className="rounded bg-red-800 px-4 py-2 text-white disabled:opacity-60"
          disabled={busy || phrase !== confirmation}>Delete workspace data</button>
      </form>
    </>}
  </section>;
}
