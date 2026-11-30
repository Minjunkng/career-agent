"use client";

import { useEffect, useState } from "react";

type Row = {
  id: string; job_id: string; version: number; snapshot_id: string;
  title: string; employer: string; status: string; deadline: string | null;
  outcome: string | null; reason?: string; receipt?: { reference: string };
};
type Detail = Row & { snapshot: {
  artifact_id: string; job_url?: string; adapter: string;
  pdf_sha256?: string;
  form?: { fields: Record<string, string>; unresolved?: string[] };
  materials: { cover_letter?: { text: string; status?: string };
    answers?: { question: string; value?: string; status?: string }[] };
} };
type Policy = { revision: number; auto_submit: boolean; paused: boolean; controlled: boolean };
type Activity = { id: number; kind: string; at: string };
type Operations = { workers: { role: string; seen_at: string; recent: boolean;
  capabilities: Record<string, boolean> }[]; queue: Record<string, number>;
  oldest_queued_at: string | null; matching: { calls_today: number; estimated_month_micros: number };
  daily: { date: string; confirmed: number; uncertain: number; held: number;
    notification_failures: number; active_sources: number; input_tokens: number; output_tokens: number };
  hold_reasons: { reason: string; count: number }[] };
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
  const [letterText, setLetterText] = useState("");
  const [answerEdits, setAnswerEdits] = useState<Record<string, string>>({});
  const questionList = [...new Set(questions.split("\n").map((line) => line.trim()).filter(Boolean))];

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
    const item = await request("applications/" + ident) as Detail;
    const answers = item.snapshot.materials.answers ?? [];
    setQuestions(answers.map((answer) => answer.question).join("\n"));
    setLetter(!!item.snapshot.materials.cover_letter);
    setLetterText(item.snapshot.materials.cover_letter?.status === "owner_edit"
      ? item.snapshot.materials.cover_letter.text : "");
    setAnswerEdits(Object.fromEntries(answers.filter((answer) => answer.status === "owner_edit")
      .map((answer) => [answer.question, answer.value ?? ""])));
    setDetail(item);
  }

  async function preview(item: Detail) {
    const path = "/api/owner/jobs/" + item.job_id + "/artifacts/" + item.snapshot.artifact_id;
    const options = { headers: { Authorization: "Bearer " + token }, cache: "no-store" as const };
    const [document, source] = await Promise.all([fetch(path, options), fetch(path + "?pdf=false", options)]);
    if (!document.ok || !source.ok) throw new Error("Artifact unavailable.");
    setTex(await source.text());
    setPdf(URL.createObjectURL(await document.blob()));
  }

  function exportInterview(item: Detail) {
    const data = {
      title: item.title, employer: item.employer, status: item.status, outcome: item.outcome,
      posting: item.snapshot.job_url, snapshot_id: item.snapshot_id,
      resume_sha256: item.snapshot.pdf_sha256, reference: item.receipt?.reference,
      materials: item.snapshot.materials, fields: item.snapshot.form?.fields,
    };
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], {
      type: "application/json",
    }));
    const link = document.createElement("a");
    link.href = url;
    link.download = "private-interview-reference.json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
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
        await request("operations/notification-test", "POST");
        setMessage("Test queued. Use Load applications to refresh the activity log.");
      })}>Send a test notification</button>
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
      {["interview", "offer"].includes(detail.outcome ?? "") &&
        <button type="button" className="underline" onClick={() => exportInterview(detail)}>
          Export private interview reference
        </button>}
      {detail.snapshot.adapter === "manual" && <p>Continue this application on the employer site.</p>}
      {detail.snapshot.job_url && /^https:\/\//i.test(detail.snapshot.job_url) &&
        <a className="block underline" href={detail.snapshot.job_url} target="_blank" rel="noreferrer">
          Open the job posting
        </a>}
      {detail.snapshot.form && <dl className="grid gap-1 sm:grid-cols-2">
        {Object.entries(detail.snapshot.form.fields).map(([key, value]) =>
          <div key={key}><dt className="font-semibold">{key}</dt><dd className="break-words">{value}</dd></div>)}
      </dl>}
      {!!detail.snapshot.form?.unresolved?.length &&
        <p>Required fields need review · {detail.snapshot.form.unresolved.join(", ")}</p>}
      {detail.snapshot.materials.cover_letter &&
        <p className="whitespace-pre-wrap">{detail.snapshot.materials.cover_letter.text}</p>}
      {detail.snapshot.materials.answers?.map((answer, index) => <p key={index}>
        <strong>{answer.question}</strong><br />
        {answer.status === "draft_for_review" && <span>Draft from verified evidence · </span>}
        {answer.value ?? "Owner response needed"}
      </p>)}
      {detail.snapshot.adapter === "manual" && ["manual", "held"].includes(detail.status) &&
        <form className="my-3 space-y-2" onSubmit={(event) => {
          event.preventDefault();
          void run(async () => {
            if (questionList.length > 30) throw new Error("Enter up to 30 screening questions.");
            const assessment = await request("jobs/" + detail.job_id + "/assessment") as
              { resume?: { id: string; status: string } };
            if (!assessment.resume || assessment.resume.status !== "ready") {
              throw new Error("Wait for the current résumé to finish generating.");
            }
            await request("applications/" + detail.id + "/materials", "POST", {
              artifact_id: assessment.resume.id, version: detail.version, cover_letter: letter,
              cover_letter_text: letter ? letterText : null,
              questions: questionList.map((question) => ({ question })),
              edited_answers: questionList.filter((question) => answerEdits[question]?.trim())
                .map((question) => ({ question, value: answerEdits[question] })),
            });
            await Promise.all([open(detail.id), refresh()]);
          });
        }}>
          <label className="block"><input type="checkbox" checked={letter}
            onChange={(event) => setLetter(event.target.checked)} /> Include cover letter</label>
          {letter && <label className="block">Cover letter (leave blank to generate a draft)
            <textarea className="block w-full rounded border p-2" rows={6} maxLength={12000}
              value={letterText} onChange={(event) => setLetterText(event.target.value)} />
          </label>}
          <label className="block">Screening questions, one per line
            <textarea className="block w-full rounded border p-2" rows={3} maxLength={15000}
              value={questions} onChange={(event) => setQuestions(event.target.value)} />
          </label>
          {questionList.slice(0, 30).map((question) => <label key={question} className="block break-words">
            {question}
            <textarea className="block w-full rounded border p-2" rows={2} maxLength={1500}
              value={answerEdits[question] ?? ""}
              onChange={(event) => setAnswerEdits((old) => ({ ...old, [question]: event.target.value }))} />
          </label>)}
          <button className="underline" disabled={busy}>Save a new manual package</button>
        </form>}
      <button type="button" className="underline" disabled={busy}
        onClick={() => void run(() => preview(detail))}>Review exact PDF and LaTeX</button>
      {detail.snapshot.adapter === "controlled" &&
        ["held", "ready_for_review", "pending_review"].includes(detail.status) &&
        <button type="button" className="block underline" disabled={busy}
          onClick={() => void run(async () => {
            await request("applications/" + detail.id + "/prepare", "POST", {
              version: detail.version, snapshot_id: detail.snapshot_id,
            });
            await Promise.all([open(detail.id), refresh()]);
          })}>Prepare form again</button>}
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
      {operations.oldest_queued_at && <p>Oldest queued work {localTime(operations.oldest_queued_at)}</p>}
      <p>Matching calls today · {operations.matching.calls_today}</p>
      <p>Estimated matching spend this month · {new Intl.NumberFormat(undefined, {
        style: "currency", currency: "USD", maximumFractionDigits: 4,
      }).format(operations.matching.estimated_month_micros / 1_000_000)}</p>
      <h3 className="mt-3 font-semibold">Daily activity · {operations.daily.date} UTC</h3>
      <p>{operations.daily.confirmed} confirmed · {operations.daily.uncertain} uncertain · {operations.daily.held} held</p>
      <p>{operations.daily.active_sources} active sources · {operations.daily.notification_failures} notification failures</p>
      <p>{operations.daily.input_tokens} input tokens · {operations.daily.output_tokens} output tokens</p>
      {operations.hold_reasons.length > 0 && <ul className="mt-2">
        {operations.hold_reasons.map((item) => <li key={item.reason}>{item.reason} · {item.count}</li>)}
      </ul>}
    </details>}
  </section>;
}
