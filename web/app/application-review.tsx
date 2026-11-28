"use client";

import { useEffect, useState } from "react";

type Row = {
  id: string; job_id: string; version: number; snapshot_id: string;
  title: string; employer: string; status: string; deadline: string | null;
  outcome: string | null; reason?: string; receipt?: { reference: string };
};
type Detail = Row & { snapshot: {
  artifact_id: string; job_url?: string; adapter: string;
  form?: { fields: Record<string, string> };
  materials: { cover_letter?: { text: string }; answers?: { question: string; value: string }[] };
} };
type Policy = { revision: number; auto_submit: boolean; paused: boolean; controlled: boolean };
type Activity = { id: number; kind: string; at: string };
type Operations = { workers: { role: string; seen_at: string; recent: boolean;
  capabilities: Record<string, boolean> }[]; queue: Record<string, number> };
type Request = (path: string, method?: string, body?: unknown) => Promise<unknown>;

export default function ApplicationReview({ request, token, timezone }: {
  request: Request; token: string; timezone: string;
}) {
  const [rows, setRows] = useState<Row[]>([]);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [policy, setPolicy] = useState<Policy | null>(null);
  const [activity, setActivity] = useState<Activity[]>([]);
  const [operations, setOperations] = useState<Operations | null>(null);
  const [pdf, setPdf] = useState("");
  const [tex, setTex] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [questions, setQuestions] = useState("");
  const [letter, setLetter] = useState(false);

  useEffect(() => () => { if (pdf) URL.revokeObjectURL(pdf); }, [pdf]);
  const localTime = (value: string) =>
    new Date(value).toLocaleString(undefined, { timeZone: timezone, timeZoneName: "short" });

  async function refresh() {
    const [applications, current, timeline, system] = await Promise.all([
      request("applications"), request("review-policy"), request("activity"), request("operations"),
    ]);
    setRows(applications as Row[]);
    setPolicy(current as Policy);
    setActivity(timeline as Activity[]);
    setOperations(system as Operations);
  }

  async function run(action: () => Promise<void>) {
    setMessage("");
    setBusy(true);
    try { await action(); }
    catch (error) { setMessage(error instanceof Error ? error.message : "Request failed."); }
    finally { setBusy(false); }
  }

  async function open(ident: string) {
    setPdf("");
    setTex("");
    setQuestions("");
    setLetter(false);
    setDetail(await request("applications/" + ident) as Detail);
  }

  async function preview(item: Detail) {
    const path = "/api/owner/jobs/" + item.job_id + "/artifacts/" + item.snapshot.artifact_id;
    const options = { headers: { Authorization: "Bearer " + token }, cache: "no-store" as const };
    const [document, source] = await Promise.all([fetch(path, options), fetch(path + "?pdf=false", options)]);
    if (!document.ok || !source.ok) throw new Error("Artifact unavailable.");
    setTex(await source.text());
    setPdf(URL.createObjectURL(await document.blob()));
  }

  return <section aria-labelledby="application-review" className="mb-6 rounded-xl border border-[#c8d5cc] bg-white p-5">
    <div className="flex flex-wrap justify-between gap-3">
      <h2 id="application-review" className="text-xl font-semibold">Applications and activity</h2>
      <button type="button" className="underline" disabled={busy} onClick={() => void run(refresh)}>
        Load applications
      </button>
    </div>
    {message && <p role="alert" className="mt-2 text-red-800">{message}</p>}
    {policy && <div className="my-3 flex flex-wrap gap-4">
      <button type="button" className="underline" disabled={busy} onClick={() => void run(async () => {
        await request("review-policy", "PUT", { revision: policy.revision,
          auto_submit: policy.auto_submit, paused: !policy.paused });
        await refresh();
      })}>{policy.paused ? "Resume controlled submission" : "Pause submission"}</button>
      {policy.controlled && <label>
        <input type="checkbox" checked={policy.auto_submit} disabled={busy}
          onChange={(event) => {
            const enabled = event.target.checked;
            void run(async () => {
              await request("review-policy", "PUT", { revision: policy.revision,
                auto_submit: enabled, paused: policy.paused });
              await refresh();
            });
          }} /> Enable 24-hour submission to the controlled portal
      </label>}
    </div>}
    {policy && !rows.length && <p>No applications queued.</p>}
    <ul className="divide-y">
      {rows.map((item) => <li key={item.id} className="flex flex-wrap justify-between gap-2 py-2">
        <button type="button" className="underline" disabled={busy}
          onClick={() => void run(() => open(item.id))}>{item.title} · {item.employer}</button>
        <span>{item.status.replaceAll("_", " ")}</span>
      </li>)}
    </ul>
    {detail && <div className="mt-3 space-y-3 rounded border p-3">
      <h3 className="font-semibold">{detail.title} · {detail.employer}</h3>
      <p>{detail.status.replaceAll("_", " ")}{detail.reason && " · " + detail.reason}</p>
      {detail.deadline && <p>Review deadline {localTime(detail.deadline)}</p>}
      {detail.receipt && <p>Controlled receipt {detail.receipt.reference}</p>}
      {detail.outcome && <p>Recorded outcome {detail.outcome.replaceAll("_", " ")}</p>}
      {detail.snapshot.adapter === "manual" && <p>Continue this application on the employer site.</p>}
      {detail.snapshot.job_url && /^https:\/\//i.test(detail.snapshot.job_url) &&
        <a className="block underline" href={detail.snapshot.job_url} target="_blank" rel="noreferrer">
          Open the job posting
        </a>}
      {detail.snapshot.form && <dl className="grid gap-1 sm:grid-cols-2">
        {Object.entries(detail.snapshot.form.fields).map(([key, value]) =>
          <div key={key}><dt className="font-semibold">{key}</dt><dd className="break-words">{value}</dd></div>)}
      </dl>}
      {detail.snapshot.materials.cover_letter &&
        <p className="whitespace-pre-wrap">{detail.snapshot.materials.cover_letter.text}</p>}
      {detail.snapshot.materials.answers?.map((answer, index) => <p key={index}>
        <strong>{answer.question}</strong><br />{answer.value ?? "Owner response needed"}
      </p>)}
      {detail.snapshot.adapter === "manual" && ["manual", "held"].includes(detail.status) &&
        <form className="my-3 space-y-2" onSubmit={(event) => {
          event.preventDefault();
          void run(async () => {
            const assessment = await request("jobs/" + detail.job_id + "/assessment") as
              { resume?: { id: string; status: string } };
            if (!assessment.resume || assessment.resume.status !== "ready") {
              throw new Error("Wait for the current résumé to finish generating.");
            }
            await request("applications/" + detail.id + "/materials", "POST", {
              artifact_id: assessment.resume.id, version: detail.version, cover_letter: letter,
              questions: questions.split("\n").map((line) => line.trim()).filter(Boolean)
                .map((question) => ({ question })),
            });
            await Promise.all([open(detail.id), refresh()]);
          });
        }}>
          <label className="block"><input type="checkbox" checked={letter}
            onChange={(event) => setLetter(event.target.checked)} /> Include draft cover letter</label>
          <label className="block">Screening questions, one per line
            <textarea className="block w-full rounded border p-2" rows={3} maxLength={15000}
              value={questions} onChange={(event) => setQuestions(event.target.value)} />
          </label>
          <button className="underline" disabled={busy}>Save a new manual package</button>
        </form>}
      <button type="button" className="underline" disabled={busy}
        onClick={() => void run(() => preview(detail))}>Review exact PDF and LaTeX</button>
      {pdf && <div className="grid gap-4 sm:grid-cols-2">
        <iframe title="Reviewed application PDF" src={pdf} className="min-h-80 w-full" />
        <pre className="max-h-80 overflow-auto whitespace-pre-wrap">{tex}</pre>
        <a href={pdf} download="resume.pdf" className="underline">Download PDF</a>
      </div>}
      {["manual", "ready_for_review", "pending_review", "approved", "submitting", "held"].includes(detail.status) &&
        <div className="flex flex-wrap gap-4">
          {["hold", "reject", ...(["ready_for_review", "pending_review"].includes(detail.status)
            ? ["approve"] : [])].map((action) => <button type="button" key={action} className="underline"
              disabled={busy} onClick={() => void run(async () => {
                await request("applications/" + detail.id + "/decision", "POST",
                  { version: detail.version, snapshot_id: detail.snapshot_id, action });
                await Promise.all([open(detail.id), refresh()]);
              })}>{action === "approve" ? "Approve controlled submission" :
                action[0].toUpperCase() + action.slice(1)}</button>)}
        </div>}
      {["manual", "submitted"].includes(detail.status) && <label className="block">
        Record an outcome{" "}
        <select value={detail.outcome ?? ""} disabled={busy} onChange={(event) => {
          const outcome = event.target.value;
          void run(async () => {
            await request("applications/" + detail.id + "/outcome", "PUT",
              { version: detail.version, outcome });
            await Promise.all([open(detail.id), refresh()]);
          });
        }}>
          <option value="" disabled>Select outcome</option>
          {["submitted_manually", "interview", "rejected", "offer", "withdrawn"].map((outcome) =>
            <option key={outcome} value={outcome}>{outcome.replaceAll("_", " ")}</option>)}
        </select>
      </label>}
    </div>}
    {activity.length > 0 && <details className="mt-3">
      <summary>Recent activity</summary>
      <ul className="divide-y">{activity.map((event) => <li key={event.id} className="py-1">
        {event.kind.replaceAll(/[._]/g, " ")} · {localTime(event.at)}
      </li>)}</ul>
    </details>}
    {operations && <details className="mt-3">
      <summary>Worker health and backlog</summary>
      {!operations.workers.length && <p>No worker heartbeat yet.</p>}
      <ul>{operations.workers.map((worker) => <li key={worker.role}>
        {worker.role} · {worker.recent ? "active" : "heartbeat overdue"} ·{" "}
        {Object.keys(worker.capabilities).filter((key) => worker.capabilities[key]).join(", ") ||
          "no enabled capabilities"}
      </li>)}</ul>
      {Object.entries(operations.queue).map(([status, count]) => <p key={status}>
        {status} · {count}
      </p>)}
    </details>}
  </section>;
}
