"use client";

import { useEffect, useState } from "react";

type Row = {
  id: string; job_id: string; version: number; snapshot_id: string;
  title: string; employer: string; status: string; deadline: string | null;
  reminder_sent?: boolean;
  outcome: string | null; reason?: string; receipt?: { reference: string };
};
type Detail = Row & {
  resume_evidence: { id: string; text: string; evidence_revisions?: Record<string, number> }[];
  mappable_fields?: { name: string; label: string }[];
  form_changes?: { schema_changed: boolean; added: string[]; removed: string[];
    changed: string[]; values_changed: string[] } | null;
  snapshot: {
  artifact_id: string; job_url?: string; adapter: string;
  pdf_sha256?: string;
  form?: { fields: Record<string, string>; unresolved?: string[];
    schema?: { name: string; label: string; required: boolean }[] };
  materials: { cover_letter?: { text: string; status?: string; source?: string };
    answers?: { question: string; value?: string; status?: string; source?: string; reason?: string;
      answer_revision?: number; evidence_revisions?: Record<string, number> }[];
    ai_draft?: { model: string; schema: string } };
} };
type Policy = { revision: number; auto_submit: boolean; paused: boolean; controlled: boolean };
type Activity = { id: number; kind: string; at: string };
type AIUsage = { estimated_micros: number; reserved_micros: number; calls: number };
type AITaskUsage = { today: AIUsage; month: AIUsage; configuration?: {
  model: string; input_usd_per_million: string; output_usd_per_million: string;
} | null };
type TaskLimit = { daily_calls?: number; monthly_limit_micros?: number;
  daily_limit_micros?: number };
type Operations = { workers: { role: string; seen_at: string; recent: boolean;
  capabilities: Record<string, boolean> }[]; queue: Record<string, number>;
  oldest_queued_at: string | null; matching: { calls_today: number };
  ai_budget: { month_utc: string; estimated_micros: number; reserved_micros: number;
    today: AIUsage; tasks?: Record<string, AITaskUsage>;
    calls: number; in_flight?: number; limits_conflict: boolean; limits: { daily_matching_calls?: number;
      matching_concurrency?: number; monthly_limit_micros: number; daily_limit_micros: number;
      daily_calls?: number | null; concurrency?: number | null;
      task_limits?: Record<string, TaskLimit> } | null };
  notification_test: { status: string; channel: string | null; requested_at: string } | null;
  ai_drafting_enabled?: boolean;
  owner_ai_configured?: boolean | null;
  daily: { date: string; confirmed: number; uncertain: number; held: number;
    notification_failures: number; active_sources: number; input_tokens: number; output_tokens: number };
  hold_reasons: { reason: string; count: number }[] };
type Request = (path: string, method?: string, body?: unknown) => Promise<unknown>;

const aiTasks: Record<string, string> = {
  matching: "Matching",
  "resume-evidence-extraction": "Résumé evidence import",
  "material-drafting": "Application drafts",
  "synthetic-smoke": "Synthetic provider check",
};

const usd = (micros: number) => new Intl.NumberFormat(undefined, {
  style: "currency", currency: "USD", maximumFractionDigits: 6,
}).format(micros / 1_000_000);

function usageText(usage: AIUsage, spendLimit?: number) {
  return [`${usd(usage.estimated_micros)} estimated spend`, `${usd(usage.reserved_micros)} reserved`,
    ...(spendLimit === undefined ? [] : [`${usd(spendLimit)} limit`])].join(" · ");
}

export default function ApplicationReview({ request, token, timezone, verifiedAnswers }: {
  request: Request; token: string; timezone: string;
  verifiedAnswers: { id: string; title: string; text: string; revision: number }[];
}) {
  const [rows, setRows] = useState<Row[]>([]);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [policy, setPolicy] = useState<Policy | null>(null);
  const [activity, setActivity] = useState<Activity[]>([]);
  const [operations, setOperations] = useState<Operations | null>(null);
  const [clock, setClock] = useState(0);
  const [pdf, setPdf] = useState("");
  const [tex, setTex] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [questions, setQuestions] = useState("");
  const [letterText, setLetterText] = useState("");
  const [answerEdits, setAnswerEdits] = useState<Record<string, string>>({});
  const questionList = [...new Set(questions.split("\n").map((line) => line.trim()).filter(Boolean))];
  const channelTest = operations?.notification_test;
  const reviewWorkers = operations?.workers.filter((worker) =>
    worker.recent && worker.capabilities.review) ?? [];

  useEffect(() => () => { if (pdf) URL.revokeObjectURL(pdf); }, [pdf]);
  const activeDeadline = detail?.status === "pending_review" ? detail.deadline : null;
  useEffect(() => {
    if (!activeDeadline) return;
    const timer = window.setInterval(() => setClock(Date.now()), 15_000);
    return () => window.clearInterval(timer);
  }, [activeDeadline]);
  const minutesLeft = activeDeadline ? Math.max(0, Math.ceil(
    (Date.parse(activeDeadline) - clock) / 60_000,
  )) : null;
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
    setLetterText(item.snapshot.materials.cover_letter?.status === "owner_edit"
      ? item.snapshot.materials.cover_letter.text : "");
    setAnswerEdits(Object.fromEntries(answers.filter((answer) => answer.status === "owner_edit")
      .map((answer) => [answer.question, answer.value ?? ""])));
    setClock(Date.now());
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
    <section id="ai-setup" className="mt-3" aria-labelledby="ai-setup-heading">
      <h3 id="ai-setup-heading" className="font-semibold">AI connection and budget</h3>
      {operations ? <>
        {operations.workers.some((worker) => worker.recent && worker.capabilities.local_matching) &&
          <p>Local evidence matching is active.</p>}
        {operations.ai_budget.limits?.daily_matching_calls !== undefined ? <p>
          Analysis worker configured · {operations.matching.calls_today} of {
            operations.ai_budget.limits.daily_matching_calls} matching requests today · {
            operations.ai_budget.limits.matching_concurrency} concurrent
        </p> : <p>{operations.ai_budget.limits_conflict ? "API and analysis services report conflicting limits" :
          "No active paid analysis worker reports budget settings"}</p>}
        {operations.owner_ai_configured === false &&
          <p>Check the key, model, token rates and budget for enabled owner AI actions.</p>}
        {operations.ai_budget.in_flight !== undefined && <p>
          {operations.ai_budget.in_flight}{
            operations.ai_budget.limits?.concurrency != null
              && ` of ${operations.ai_budget.limits.concurrency}`
          } shared AI requests in flight
        </p>}
        {operations.ai_budget.today.calls !== undefined && <p>
          {operations.ai_budget.today.calls}{
            operations.ai_budget.limits?.daily_calls != null && ` of ${operations.ai_budget.limits.daily_calls}`
          } paid requests reserved today
        </p>}
        <p>Today UTC · {usageText(operations.ai_budget.today,
          operations.ai_budget.limits?.daily_limit_micros)}</p>
        <p>{operations.ai_budget.month_utc} UTC · {usageText(operations.ai_budget,
          operations.ai_budget.limits?.monthly_limit_micros)}</p>
        {operations.ai_budget.tasks && <details>
          <summary className="cursor-pointer underline">Usage by AI task</summary>
          <dl className="mt-2 space-y-2">
            {Object.entries(operations.ai_budget.tasks).map(([task, usage]) => {
              const limit = operations.ai_budget.limits?.task_limits?.[task];
              const pricing = usage.configuration;
              return <div key={task}>
                <dt className="font-medium">{aiTasks[task] ?? task}</dt>
                {pricing && <dd>{pricing.model} · {pricing.input_usd_per_million} input / {
                  pricing.output_usd_per_million} output USD per million tokens</dd>}
                <dd>Today UTC · {usage.today.calls}{
                  limit?.daily_calls !== undefined && ` of ${limit.daily_calls}`
                } requests · {usageText(usage.today, limit?.daily_limit_micros)}</dd>
                <dd>Month UTC · {usage.month.calls} requests · {
                  usageText(usage.month, limit?.monthly_limit_micros)
                }</dd>
              </div>;
            })}
          </dl>
        </details>}
      </> : null}
      <button type="button" className="underline" disabled={busy}
        onClick={() => void run(async () => setOperations(await request("operations") as Operations))}>
        {operations ? "Refresh setup status" : "Check setup status"}
      </button>
    </section>
    {operations && <section className="my-3 space-y-1" aria-labelledby="notifications-setup-heading">
      <h3 id="notifications-setup-heading" className="font-semibold">Notifications</h3>
      <p>{reviewWorkers.length === 0 ? "No active review worker" :
        reviewWorkers.every((worker) => worker.capabilities.smtp) ? "Active channel · Email" :
          reviewWorkers.some((worker) => worker.capabilities.smtp) ? "Review workers use different channels" :
            "Active channel · Dashboard inbox"}</p>
      {channelTest && <p>Test requested {localTime(channelTest.requested_at)} · {
        channelTest.status === "delivered" ?
          channelTest.channel === "smtp" ? "Accepted by mail server" :
            channelTest.channel === "inbox" ? "Delivered to dashboard inbox" : "Delivered" :
          channelTest.status === "dead" ? "Delivery failed" :
            channelTest.status === "obsolete" ? "Cancelled" : "Waiting for delivery"
      }</p>}
      <button type="button" className="underline" disabled={busy || !reviewWorkers.length ||
        channelTest?.status === "queued" || channelTest?.status === "notifying"}
        onClick={() => void run(async () => {
          await request("operations/notification-test", "POST");
          setOperations(await request("operations") as Operations);
        })}>Send a test notification</button>
    </section>}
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
      {detail.deadline && <p>Review deadline <time dateTime={detail.deadline}>
        {localTime(detail.deadline)}
      </time>{minutesLeft === null ? "" : minutesLeft === 0 ? " · Review window elapsed" :
          ` · ${Math.floor(minutesLeft / 60)} h ${minutesLeft % 60} min remaining`}</p>}
      {activeDeadline && <p>{detail.reminder_sent ? "Review reminder delivered" : "Review notice delivered"}</p>}
      {detail.receipt && <p>Controlled receipt {detail.receipt.reference}</p>}
      {detail.outcome && <p>Recorded outcome {detail.outcome.replaceAll("_", " ")}</p>}
      {["interview", "offer"].includes(detail.outcome ?? "") &&
        <button type="button" className="underline" onClick={() => exportInterview(detail)}>
          Export private interview reference
        </button>}
      {detail.snapshot.adapter === "manual" && <p>Continue this application on the employer site.</p>}
      {detail.snapshot.adapter === "manual" && detail.snapshot.form &&
        <p>Local form preview from the employer’s public questions.</p>}
      {detail.snapshot.job_url && /^https:\/\//i.test(detail.snapshot.job_url) &&
        <a className="block underline" href={detail.snapshot.job_url} target="_blank" rel="noreferrer">
          Open the job posting
        </a>}
      {detail.snapshot.form && <dl className="grid gap-1 sm:grid-cols-2">
        {Object.entries(detail.snapshot.form.fields).map(([key, value]) =>
          <div key={key}><dt className="font-semibold">
            {detail.snapshot.form?.schema?.find((field) => field.name === key)?.label || key}
          </dt><dd className="break-words">{value}</dd></div>)}
      </dl>}
      {!!detail.snapshot.form?.unresolved?.length &&
        <p>Required fields need review · {detail.snapshot.form.unresolved.map((name) =>
          detail.snapshot.form?.schema?.find((field) => field.name === name)?.label.trim() || name
        ).join(", ")}</p>}
      {!!detail.mappable_fields?.length && verifiedAnswers.length > 0 && <form
        className="space-y-2" onSubmit={(event) => {
          event.preventDefault();
          const data = new FormData(event.currentTarget);
          const answer = verifiedAnswers.find((entry) => entry.id === data.get("answer"));
          if (!answer) return;
          void run(async () => {
            await request("applications/" + detail.id + "/prepare", "POST", {
              version: detail.version, snapshot_id: detail.snapshot_id,
              mapping: { field: data.get("field"), answer_id: answer.id, answer_revision: answer.revision },
            });
            await Promise.all([open(detail.id), refresh()]);
          });
        }}>
        <label className="block">Unresolved technical field
          <select name="field" className="block w-full rounded border p-1" required>
            {detail.mappable_fields.map((field) =>
              <option key={field.name} value={field.name}>{field.label}</option>)}
          </select>
        </label>
        <label className="block">Verified answer
          <select name="answer" className="block w-full rounded border p-1" required>
            <option value="">Choose an answer</option>
            {verifiedAnswers.map((answer) =>
              <option key={answer.id} value={answer.id}>{answer.title} · {answer.text}</option>)}
          </select>
        </label>
        <button className="underline" disabled={busy}>Map answer and prepare again</button>
      </form>}
      {detail.form_changes && (detail.form_changes.schema_changed ||
        detail.form_changes.values_changed.length > 0) && <details>
        <summary>Changes since the previous prepared form</summary>
        {detail.form_changes.schema_changed && <p>The form schema changed.</p>}
        {detail.form_changes.added.length > 0 && <p>Added · {detail.form_changes.added.join(", ")}</p>}
        {detail.form_changes.removed.length > 0 && <p>Removed · {detail.form_changes.removed.join(", ")}</p>}
        {detail.form_changes.changed.length > 0 && <p>Updated · {detail.form_changes.changed.join(", ")}</p>}
        {detail.form_changes.values_changed.length > 0 &&
          <p>Changed values · {detail.form_changes.values_changed.join(", ")}</p>}
      </details>}
      {detail.snapshot.materials.cover_letter && <>
        {detail.snapshot.materials.cover_letter.source === "ai_evidence_selection" &&
          <p className="font-medium">Cover letter draft from AI-selected evidence</p>}
        <p className="whitespace-pre-wrap">{detail.snapshot.materials.cover_letter.text}</p>
      </>}
      {detail.snapshot.materials.answers?.map((answer, index) => <p key={index}>
        <strong>{answer.question}</strong><br />
        {answer.status === "draft_for_review" && <span>{
          answer.source === "ai_evidence_selection" ? "AI-selected evidence" : "Draft from verified evidence"
        } · </span>}
        {answer.value ?? "Owner response needed"}
        {answer.source === "owner_field_mapping" &&
          <small className="block">Owner-mapped verified answer</small>}
        {answer.status === "held" && answer.reason && <small className="block">{answer.reason}</small>}
        {answer.answer_revision != null &&
          <small className="block">Approved answer revision {answer.answer_revision}</small>}
        {Object.entries(answer.evidence_revisions ?? {}).map(([id, revision]) =>
          <small className="block break-all" key={id}>Evidence {id} · revision {revision}</small>)}
      </p>)}
      {(detail.snapshot.pdf_sha256 || detail.resume_evidence.length > 0) && <details>
        <summary>Résumé evidence and file checksum</summary>
        {detail.snapshot.pdf_sha256 && <p className="break-all">PDF SHA-256 {detail.snapshot.pdf_sha256}</p>}
        <ul className="space-y-2">{detail.resume_evidence.map((item) => <li key={item.id}>
          <p className="break-words">{item.text}</p>
          {Object.entries(item.evidence_revisions ?? {}).map(([id, revision]) =>
            <small className="block break-all" key={id}>Evidence {id} · revision {revision}</small>)}
        </li>)}</ul>
      </details>}
      {detail.snapshot.adapter === "manual" && !detail.outcome &&
        ["manual", "held"].includes(detail.status) &&
        <form className="my-3 space-y-2" onSubmit={(event) => {
          event.preventDefault();
          const useAi = (event.nativeEvent as SubmitEvent).submitter?.getAttribute("value") === "ai";
          void run(async () => {
            if (questionList.length > 30) throw new Error("Enter up to 30 screening questions.");
            const assessment = await request("jobs/" + detail.job_id + "/assessment") as
              { resume?: { id: string; status: string } };
            if (!assessment.resume || assessment.resume.status !== "ready") {
              throw new Error("Wait for the current résumé to finish generating.");
            }
            await request("applications/" + detail.id + "/materials", "POST", {
              artifact_id: assessment.resume.id, version: detail.version,
              use_ai: useAi,
              cover_letter_text: letterText || null,
              questions: questionList.map((question) => ({ question })),
              edited_answers: questionList.filter((question) => answerEdits[question]?.trim())
                .map((question) => ({ question, value: answerEdits[question] })),
            });
            await Promise.all([open(detail.id), refresh()]);
          });
        }}>
          <label className="block">Your cover letter, if the employer requires one
            <textarea className="block w-full rounded border p-2" rows={6} maxLength={12000}
              value={letterText} onChange={(event) => setLetterText(event.target.value)} />
          </label>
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
          <div className="flex flex-wrap gap-3">
            <button className="underline" disabled={busy}>Save a new manual package</button>
            {operations?.ai_drafting_enabled && <button className="underline" disabled={busy}
              type="submit" value="ai">Draft with AI for review</button>}
          </div>
          {operations?.ai_drafting_enabled && <p className="text-sm">
            AI drafting sends verified statements and eligible questions to the configured provider
            and uses your AI budget. Review the resulting manual package before use.
          </p>}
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
