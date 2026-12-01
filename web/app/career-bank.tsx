"use client";

import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import ApplicationReview from "./application-review";
import ImportReview, { type ImportSource } from "./import-review";
import WorkspacePrivacy from "./workspace-privacy";

const kinds = ["experience", "education", "project", "skill", "accomplishment", "bullet", "answer"];
type Profile = {
  name: string; email: string; phone: string; portfolio_url: string; location: string; timezone: string;
  target_roles: string[]; regions: string[]; work_mode: string;
  automation_max_age_days: number; automation_allow_unknown_dates: boolean;
  automation_allow_initial_backfill: boolean;
  resume_template: "standard" | "compact" | null;
  resume_style_source: string;
  require_region: boolean; require_work_mode: boolean;
};
type Fact = {
  kind: string; title: string; text: string; provenance: string;
  organization: string | null; started_on: string | null; ended_on: string | null;
  tags: string[]; evidence_ids: string[]; reuse_scope: string | null; valid_until: string | null;
};
type RecordView = Fact & { id: string; revision: number; state: string };
type Bank = { profile: Profile; revision: number; records: RecordView[] };
type SourceConfig = { adapter: string; board: string; employer: string; interval: number;
  enabled: boolean; page_url?: string };
type SourceView = { id: string; config: SourceConfig; next_poll: string; discovered_from?: string;
  health: { count?: number; details_verified?: number; last_success?: string; error?: string;
    notifier_details_checked?: number; notifier_excluded?: number; notifier_held?: number;
    suggested_boards?: SourceConfig[];
    linked_scan?: { checked: number; available: number; blocked: number; failed: number } } };
type JobView = { id: string; title: string; employer: string; location: string | null; url: string;
  open: boolean; source_listed?: boolean; listing_only?: boolean; published_at?: string;
  first_seen?: string; application_readiness: string; source_count: number };
type AssessmentView = { status: string; error: string | null; job_version?: number;
  resume_style?: string; description?: string;
  resume: { id: string; status: string; error: string | null } | null;
  assessment: null | {
  score: number | null; eligibility: string; preference_fit?: number | null; model?: string;
  fallback_reason?: string | null;
  requirements: Array<{
    quote: string; priority: string; level: string; evidence_ids: string[]; rationale: string;
    evidence_quotes?: { evidence_id: string; text: string }[];
  }>;
} };
const field = "mt-1 block w-full rounded border border-[#9db7a9] bg-white px-3 py-2";
const button = "rounded bg-[#193830] px-4 py-2 text-white disabled:opacity-60";
const panel = "mb-6 rounded-xl border border-[#c8d5cc] bg-white p-5";

function Field({ label, children }: { label: string; children: ReactNode }) {
  return <label className="block text-sm font-medium">{label}{children}</label>;
}

export default function CareerBank({ canDiscover, canUseAIImports }: {
  canDiscover: boolean; canUseAIImports: boolean;
}) {
  const [token, setToken] = useState("");
  const [bank, setBank] = useState<Bank | null>(null);
  const [editing, setEditing] = useState<RecordView | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [sources, setSources] = useState<SourceView[]>([]);
  const [boardSuggestions, setBoardSuggestions] = useState<SourceConfig[]>([]);
  const [jobs, setJobs] = useState<JobView[]>([]);
  const [offset, setOffset] = useState(0);
  const [assessment, setAssessment] = useState<{ id: string; result: AssessmentView } | null>(null);
  const [importFormat, setImportFormat] = useState("text");
  const [extraction, setExtraction] = useState("structured");
  const [importPreview, setImportPreview] = useState<{
    record: Fact; source: ImportSource;
  }[] | null>(null);
  const [resume, setResume] = useState<{ id: string; pdf: string; tex: string } | null>(null);

  useEffect(() => () => { if (resume) URL.revokeObjectURL(resume.pdf); }, [resume]);

  async function previewResume(jobId: string, artifactId: string) {
    const path = "/api/owner/jobs/" + jobId + "/artifacts/" + artifactId;
    const headers = { Authorization: "Bearer " + token.trim() };
    const [pdf, tex] = await Promise.all([
      fetch(path, { headers, cache: "no-store" }),
      fetch(path + "?pdf=false", { headers, cache: "no-store" }),
    ]);
    if (!pdf.ok || !tex.ok) throw new Error("Could not retrieve the résumé.");
    const [blob, source] = await Promise.all([pdf.blob(), tex.text()]);
    setResume({ id: artifactId, pdf: URL.createObjectURL(blob), tex: source });
  }

  async function request(path: string, method = "GET", body?: unknown) {
    const response = await fetch("/api/owner/" + path, {
      method,
      headers: { Authorization: "Bearer " + token.trim(), "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
      cache: "no-store",
    });
    const result = await response.json();
    if (!response.ok) {
      const detail = result.detail;
      throw new Error(typeof detail === "string" ? detail :
        Array.isArray(detail) ? detail.map((entry) => entry.msg).join(" · ") : "Request failed");
    }
    return result;
  }

  async function load() {
    const [profile, records] = await Promise.all([request("profile"), request("experience")]);
    setBank({ ...profile, records });
    if (canDiscover) await loadDiscovery(offset);
  }

  async function loadDiscovery(position: number) {
    const [sourceRows, jobRows] = await Promise.all([request("sources"), request("jobs?offset=" + position)]);
    setSources(sourceRows);
    setJobs(jobRows);
    setOffset(position);
  }

  function saveSource(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = Object.fromEntries(new FormData(form));
    void run(async () => {
      await request("sources", "PUT", { ...values, interval: Number(values.interval), enabled: true,
        page_polling_permitted: values.page_polling_permitted === "on",
        auto_enroll_public_boards: values.auto_enroll_public_boards === "on",
        scan_linked_pages: values.scan_linked_pages === "on",
        render_public_page: values.render_public_page === "on" });
      form.reset();
      await loadDiscovery(0);
    }, "Source registered. The worker will run the first scan.");
  }

  function enrollSources(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = new FormData(form);
    const boardUrls = String(values.get("board_urls")).split("\n").map((url) => url.trim()).filter(Boolean);
    void run(async () => {
      await request("sources/enroll", "POST", { employer: values.get("employer"), board_urls: boardUrls });
      form.reset();
      await loadDiscovery(0);
    }, "Registered the supported board URLs for this employer.");
  }

  function enrollEmployerCSV(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = new FormData(form);
    void run(async () => {
      await request("sources/enroll-csv", "POST", { content: values.get("content") });
      form.reset();
      await loadDiscovery(0);
    }, "Registered the boards in the employer list.");
  }

  function importCareerPage(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = Object.fromEntries(new FormData(form));
    void run(async () => {
      const result = await request("sources/page-snapshot", "POST", values);
      setBoardSuggestions(result.suggested_boards);
      await loadDiscovery(0);
    }, "Career page imported.");
  }

  async function run(action: () => Promise<void>, message = "") {
    setError("");
    setNotice("");
    setBusy(true);
    try { await action(); setNotice(message); }
    catch (failure) { setError(failure instanceof Error ? failure.message : "Request failed"); }
    finally { setBusy(false); }
  }

  function saveProfile(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!bank) return;
    const form = new FormData(event.currentTarget);
    const list = (name: string) => String(form.get(name)).split(",").map((v) => v.trim()).filter(Boolean);
    const profile = Object.fromEntries(form);
    void run(async () => {
      await request("profile?revision=" + bank.revision, "PUT", {
        ...profile, regions: list("regions"), target_roles: list("target_roles"),
        automation_max_age_days: Number(form.get("automation_max_age_days")),
        automation_allow_unknown_dates: form.has("automation_allow_unknown_dates"),
        automation_allow_initial_backfill: form.has("automation_allow_initial_backfill"),
        resume_template: form.get("resume_template") || null,
        require_region: form.has("require_region"),
        require_work_mode: form.has("require_work_mode"),
      });
      await load();
    }, "Profile saved.");
  }

  function saveFact(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = new FormData(form);
    const fact = Object.fromEntries(values) as Record<string, unknown>;
    for (const name of ["organization", "started_on", "ended_on", "reuse_scope", "valid_until"]) {
      fact[name] = values.get(name) || null;
    }
    fact.tags = String(values.get("tags")).split(",").map((v) => v.trim()).filter(Boolean);
    fact.evidence_ids = values.getAll("evidence_ids");
    void run(async () => {
      await (editing
        ? request("experience/" + editing.id + "?revision=" + editing.revision, "PUT", fact)
        : request("experience", "POST", fact));
      form.reset();
      setEditing(null);
      await load();
    }, "Draft saved. Review it before verifying.");
  }

  async function resumeImportData(values: FormData) {
    const extraction = values.get("extraction");
    if (importFormat !== "pdf") {
      return { text: String(values.get("content")), extraction };
    }
    const file = values.get("pdf");
    if (!(file instanceof File) || !file.size || file.size > 2_000_000) {
      throw new Error("Select a PDF smaller than 2 MB.");
    }
    const encoded = await new Promise<string>((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result).split(",", 2)[1]);
      reader.onerror = () => reject(new Error("Could not read the PDF."));
      reader.readAsDataURL(file);
    });
    return { encoded, reading_order: values.get("reading_order"), extraction };
  }

  function importFacts(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const values = new FormData(form);
    const content = String(values.get("content"));
    void run(async () => {
      if (importFormat === "json") {
        const parsed = JSON.parse(content);
        const input = (Array.isArray(parsed) ? parsed : parsed.records) as RecordView[];
        const sourceIds = input.map((row) => row.id ?? null);
        const records = input.map(
          ({ id, revision, state, ...fact }: RecordView) => {
            void id; void revision; void state;
            return fact;
          },
        );
        await request("imports/records", "POST", {
          records, ...(sourceIds.some(Boolean) ? { source_ids: sourceIds } : {}),
          ...(values.has("restore_profile") ? { profile: parsed.profile, profile_revision: bank?.revision } : {}),
        });
      } else {
        await request("imports/resume-" + importFormat, "POST", await resumeImportData(values));
      }
      setImportPreview(null);
      setExtraction("structured");
      form.reset();
      await load();
    }, "Imported as drafts.");
  }

  function exportBank() {
    const file = new Blob([JSON.stringify(bank, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(file);
    const link = document.createElement("a");
    link.href = url;
    link.download = "career-bank.private.json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }

  function clearSession() {
    setToken(""); setBank(null); setEditing(null); setError(""); setNotice("");
    setSources([]); setBoardSuggestions([]); setJobs([]); setOffset(0);
    setAssessment(null); setResume(null); setImportPreview(null);
  }

  const fact = editing;
  return <section aria-labelledby="career-bank-heading" className="mb-12">
    <h1 id="career-bank-heading" className="mb-4 font-serif text-4xl">Career bank</h1>
    {error && <p role="alert" className="mb-4 text-red-800">{error}</p>}
    {notice && <p role="status" className="mb-4">{notice}</p>}
    {!bank ? <form className={panel} onSubmit={(event) => { event.preventDefault(); void run(load); }}>
      <Field label="Owner access token"><input className={field} type="password" autoComplete="off"
        required value={token} onChange={(event) => setToken(event.target.value)} /></Field>
      <button className={button + " mt-3"} disabled={busy}>Sign in</button>
    </form> : <>
      <nav aria-label="Set up your workspace" className={panel}>
        <h2 className="text-xl font-semibold">Set up your workspace</h2>
        <ul className="mt-2 flex flex-wrap gap-x-5 gap-y-3 text-sm">
          <li><a href="#owner-profile" className="underline">{bank.profile.name ? "Edit profile" : "Add your profile"}</a></li>
          <li><a href="#career-import" className="underline">Import and verify evidence</a>
            {" · "}{bank.records.filter((item) => item.state === "verified").length} verified</li>
          {canDiscover && <li><a href="#career-sites" className="underline">Configure sources</a>
            {" · "}{sources.filter((source) => source.config.enabled).length} enabled</li>}
          <li><a href="#application-review" className="underline">Review settings and worker health</a></li>
          <li><a href="#ai-setup" className="underline">Check AI connection and budget</a></li>
          <li><a href="#workspace-privacy" className="underline">Manage workspace privacy</a></li>
        </ul>
      </nav>
      <div className="mb-4 flex gap-4">
        <button type="button" className="underline" onClick={exportBank}>Export private JSON</button>
        <button type="button" className="underline" disabled={busy} onClick={clearSession}>Sign out</button>
      </div>
      <ApplicationReview request={request} token={token.trim()} timezone={bank.profile.timezone}
        verifiedAnswers={bank.records.filter((row) => row.kind === "answer" && row.state === "verified")} />
      <WorkspacePrivacy request={request} run={run} busy={busy} onErased={clearSession} />
      <form id="owner-profile" key={bank.revision} className={panel} onSubmit={saveProfile}>
        <h2 className="mb-3 text-xl font-semibold">Profile and job preferences</h2>
        <div className="grid gap-3 sm:grid-cols-2">
          {(["name", "email", "phone", "portfolio_url", "location", "timezone"] as const).map((key) =>
            <Field key={key} label={key === "portfolio_url" ? "Portfolio URL" : key.charAt(0).toUpperCase() + key.slice(1)}>
              <input className={field} name={key} defaultValue={bank.profile[key]} />
            </Field>)}
          <Field label="Target roles (comma-separated)"><input className={field} name="target_roles"
            defaultValue={bank.profile.target_roles.join(", ")} /></Field>
          <Field label="Regions (comma-separated)"><input className={field} name="regions"
            defaultValue={bank.profile.regions.join(", ")} /></Field>
          <Field label="Work mode"><select className={field} name="work_mode" defaultValue={bank.profile.work_mode}>
            {["any", "remote", "hybrid", "onsite"].map((mode) => <option key={mode}>{mode}</option>)}
          </select></Field>
          <Field label="Maximum posting age for automation (days)"><input className={field}
            name="automation_max_age_days" type="number" min={1} max={365} required
            defaultValue={bank.profile.automation_max_age_days} /></Field>
          <label className="flex items-center gap-2"><input type="checkbox"
            name="automation_allow_unknown_dates" defaultChecked={bank.profile.automation_allow_unknown_dates} />
            Allow postings with unknown publication dates</label>
          <label className="flex items-center gap-2"><input type="checkbox"
            name="automation_allow_initial_backfill" defaultChecked={bank.profile.automation_allow_initial_backfill} />
            Allow initial board inventory</label>
          <label className="flex items-center gap-2"><input type="checkbox" name="require_region"
            defaultChecked={bank.profile.require_region} /> Require a preferred region</label>
          <label className="flex items-center gap-2"><input type="checkbox" name="require_work_mode"
            defaultChecked={bank.profile.require_work_mode} /> Require the selected work mode</label>
          <Field label="Résumé template"><select className={field} name="resume_template"
            defaultValue={bank.profile.resume_template ?? ""}>
            <option value="">Use deployment default</option>
            <option value="standard">Standard</option><option value="compact">Compact</option>
          </select></Field>
          <Field label="Custom LaTeX style"><textarea className={field} name="resume_style_source"
            defaultValue={bank.profile.resume_style_source} rows={3} maxLength={1000}
            placeholder={"\\documentclass[11pt]{article}\n\\setlength{\\parskip}{4pt}"} /></Field>
        </div>
        <button className={button + " mt-3"} disabled={busy}>Save profile</button>
      </form>
      <form className={panel} onSubmit={saveFact} key={fact?.id ?? "new"}>
        <h2 className="mb-3 text-xl font-semibold">{fact ? "Edit career record" : "Add career record"}</h2>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Record type"><select className={field} name="kind" defaultValue={fact?.kind ?? "experience"}>
            {kinds.map((kind) => <option key={kind}>{kind}</option>)}</select></Field>
          <Field label="Title or question"><input className={field} name="title" required defaultValue={fact?.title} /></Field>
          <Field label="Organization"><input className={field} name="organization" defaultValue={fact?.organization ?? ""} /></Field>
          <Field label="Provenance"><input className={field} name="provenance" required defaultValue={fact?.provenance} /></Field>
          <Field label="Start date"><input className={field} name="started_on" type="date" defaultValue={fact?.started_on ?? ""} /></Field>
          <Field label="End date"><input className={field} name="ended_on" type="date" defaultValue={fact?.ended_on ?? ""} /></Field>
          <Field label="Tags (comma-separated)"><input className={field} name="tags"
            placeholder={fact?.kind === "bullet" ? "role: Inventory Analyst" : undefined}
            defaultValue={fact?.tags.join(", ")} /></Field>
          <Field label="Answer reuse scope"><input className={field} name="reuse_scope" defaultValue={fact?.reuse_scope ?? ""} /></Field>
          <Field label="Answer valid until"><input className={field} name="valid_until" type="date" defaultValue={fact?.valid_until ?? ""} /></Field>
          <Field label="Supporting evidence"><select className={field} name="evidence_ids" multiple defaultValue={fact?.evidence_ids}>
            {bank.records.filter((row) => row.id !== fact?.id && row.state === "verified" &&
              !["answer", "bullet"].includes(row.kind)).map((row) => <option key={row.id} value={row.id}>{row.title}</option>)}
          </select></Field>
        </div>
        <div className="mt-3"><Field label="Fact, bullet or answer">
          <textarea className={field} rows={3} name="text" required defaultValue={fact?.text} />
        </Field></div>
        <button className={button + " mt-3"} disabled={busy}>Save draft</button>
        {editing && <button className="ml-4 underline" type="button" onClick={() => setEditing(null)}>Cancel edit</button>}
      </form>
      <form id="career-import" className={panel} onSubmit={importFacts}>
        <h2 className="mb-3 text-xl font-semibold">Import résumé or records</h2>
        <Field label="Format"><select className={field} value={importFormat} disabled={busy}
          onChange={(event) => { setImportFormat(event.target.value); setImportPreview(null); }}>
          <option value="text">Résumé text</option><option value="pdf">Résumé PDF</option>
          <option value="json">Structured JSON</option>
          <option value="latex">LaTeX text</option>
        </select></Field>
        {importFormat === "json" && <label className="mt-3 flex items-center gap-2">
          <input type="checkbox" name="restore_profile" /> Replace profile settings from this export
        </label>}
        {importFormat !== "json" && <Field label="Extraction style">
          <select className={field} name="extraction" disabled={busy} value={extraction}
            onChange={(event) => { setExtraction(event.target.value); setImportPreview(null); }}>
            <option value="structured">Group recognized career sections</option>
            <option value="lines">Extract one draft per line</option>
            {canUseAIImports && <option value="ai">Select career evidence with AI</option>}
          </select>
        </Field>}
        {importFormat !== "json" && extraction === "ai" && <p className="mt-2 text-sm">
          The preview runs locally. AI import sends candidate résumé statements to the configured
          provider, uses your AI budget, and saves selected statements as drafts.
        </p>}
        <div className="mt-3">{importFormat === "pdf"
          ? <fieldset className="space-y-3" disabled={busy}>
            <Field label="Résumé PDF"><input className={field} type="file" name="pdf" accept=".pdf"
              required onChange={() => setImportPreview(null)} /></Field>
            <Field label="Reading order"><select className={field} name="reading_order"
              onChange={() => setImportPreview(null)}>
              <option value="document">Document order</option>
              <option value="visual">Visual rows</option>
              <option value="columns">Two columns, left first</option>
            </select></Field>
          </fieldset>
          : <Field label="Paste content"><textarea className={field} name="content" required rows={4}
            disabled={busy} onChange={() => setImportPreview(null)} /></Field>}
        </div>
        {importFormat !== "json" && <button type="button" className="mt-3 mr-3 underline" disabled={busy}
          onClick={(event) => {
            const form = event.currentTarget.form;
            if (!form?.reportValidity()) return;
            const values = new FormData(form);
            void run(async () => {
              setImportPreview(null);
              setImportPreview(await request("imports/resume-" + importFormat + "/preview",
                "POST", await resumeImportData(values)));
            });
          }}>{extraction === "ai" ? "Preview local extraction" :
            importFormat === "pdf" ? "Preview PDF extraction" : "Preview extraction"}</button>}
        {importPreview && <ol className="mt-3 divide-y max-h-80 overflow-auto">
          {importPreview.map(({ record, source }, index) => <li key={index} className="py-2">
            <small>{record.title} · {record.kind}{source.page && " · page " + source.page}
              {source.column && " · column " + source.column}{" · line "}{source.line}</small>
            {record.organization && <p className="text-sm">{record.organization} {
              [record.started_on, record.ended_on].filter(Boolean).join(" to ")
            }</p>}
            <p className="whitespace-pre-wrap break-words">{record.text}</p>
            {source.warnings?.map((warning) => <p className="text-sm" key={warning}>{warning}</p>)}
          </li>)}
        </ol>}
        <button className={button + " mt-3"} disabled={busy}>
          {importFormat !== "json" && extraction === "ai" ? "Extract drafts with AI" : "Import drafts"}
        </button>
      </form>
      <ImportReview request={request} onSaved={load} />
      <section className={panel} aria-labelledby="records-heading">
        <h2 id="records-heading" className="mb-3 text-xl font-semibold">Career records</h2>
        {bank.records.length === 0 && <p>Your career bank is empty.</p>}
        <ul className="divide-y divide-[#c8d5cc]">
          {bank.records.map((row) => <li key={row.id} className="py-3">
            <h3 className="font-semibold">{row.title}</h3>
            <p className="text-sm">{row.kind} · {row.state} · {row.provenance}</p>
            <p className="my-2 whitespace-pre-wrap break-words">{row.text}</p>
            {row.state !== "retired" && <div className="flex gap-4 text-sm">
              <button className="underline" type="button" onClick={() => setEditing(row)}>Edit</button>
              {(row.state === "draft" ? ["verify", "retire"] : ["retire"]).map((action) =>
                <button className="underline" type="button" key={action} disabled={busy} onClick={() => void run(async () => {
                  await request("experience/" + row.id + "/" + action + "?revision=" + row.revision, "POST");
                  await load();
                }, action === "verify" ? "Record verified." : "Record retired.")}>{action}</button>)}
            </div>}
          </li>)}
        </ul>
      </section>
      {canDiscover && <>
        <form id="career-sites" onSubmit={saveSource} className={panel}>
          <h2 className="mb-3 text-xl font-semibold">Monitor a company careers site</h2>
          <input type="hidden" name="adapter" value="career_page" />
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Employer"><input name="employer" className={field} required maxLength={200} /></Field>
            <Field label="Careers section URL">
              <input name="board" type="url" placeholder="https://example.com/careers"
                className={field} maxLength={2000} required />
            </Field>
            <Field label="Poll interval in minutes"><input name="interval" type="number" className={field}
              min={15} max={1440} defaultValue={60} required /></Field>
          </div>
          <div className="mt-3 space-y-2">
            <label className="flex items-center gap-2">
              <input type="checkbox" name="scan_linked_pages" defaultChecked />
              Follow links within this careers section
            </label>
            <label className="flex items-center gap-2">
              <input type="checkbox" name="render_public_page" />
              Render a public BambooHR page with the optional browser worker
            </label>
            <label className="flex items-center gap-2">
              <input type="checkbox" name="auto_enroll_public_boards" />
              Automatically enroll recognized public boards linked here
            </label>
            <label className="flex items-center gap-2">
              <input type="checkbox" name="page_polling_permitted" required />
              The employer permits the recurring reads selected above
            </label>
          </div>
          <button className={button + " mt-3"} disabled={busy}>Start monitoring</button>
        </form>
        <form onSubmit={saveSource} className={panel}>
          <h2 className="mb-3 text-xl font-semibold">Monitor Canadian listings from JobNotifier</h2>
          <input type="hidden" name="adapter" value="job_notifier" />
          <input type="hidden" name="board" value="canada" />
          <input type="hidden" name="employer" value="JobNotifier" />
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Poll interval in minutes"><input name="interval" type="number" className={field}
              min={15} max={1440} defaultValue={60} required /></Field>
            <label className="flex items-center gap-2">
              <input type="checkbox" name="page_polling_permitted" required />
              JobNotifier permits recurring reads
            </label>
          </div>
          <button className={button + " mt-3"} disabled={busy}>Add JobNotifier</button>
        </form>
        <form id="public-boards" onSubmit={saveSource} className={panel}>
          <h2 className="mb-3 text-xl font-semibold">Add a public job board</h2>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Provider"><select name="adapter" className={field} defaultValue="greenhouse">
              <option value="greenhouse">Greenhouse</option><option value="lever">Lever</option>
              <option value="lever_eu">Lever EU</option><option value="ashby">Ashby</option>
              <option value="smartrecruiters">SmartRecruiters</option>
            </select></Field>
            <Field label="Public board identifier or URL"><input name="board" className={field} required /></Field>
            <Field label="Employer"><input name="employer" className={field} required /></Field>
            <Field label="Poll interval in minutes"><input name="interval" type="number" className={field}
              min={15} max={1440} defaultValue={60} required /></Field>
          </div>
          <button className={button + " mt-3"} disabled={busy}>Register board</button>
        </form>
        <form onSubmit={enrollSources} className={panel}>
          <h2 className="mb-3 text-xl font-semibold">Enroll an employer’s public boards</h2>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Employer"><input name="employer" className={field} required maxLength={200} /></Field>
            <Field label="Supported board URLs, one per line"><textarea name="board_urls" className={field}
              required rows={3} maxLength={9000} /></Field>
          </div>
          <button className={button + " mt-3"} disabled={busy}>Enroll boards</button>
        </form>
        <form onSubmit={enrollEmployerCSV} className={panel}>
          <h2 className="mb-3 text-xl font-semibold">Enroll an employer list</h2>
          <Field label="Employer CSV"><textarea className={field} name="content" required
            rows={4} maxLength={60000} placeholder="employer,board_url" /></Field>
          <button className={button + " mt-3"} disabled={busy}>Enroll employer list</button>
        </form>
        <form onSubmit={importCareerPage} className={panel}>
          <h2 className="mb-3 text-xl font-semibold">Import a public career page snapshot</h2>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Employer"><input name="employer" className={field} required maxLength={200} /></Field>
            <Field label="Public page URL"><input name="page_url" type="url" className={field} required maxLength={2000} /></Field>
          </div>
          <Field label="Saved HTML with JobPosting data"><textarea name="html" className={field}
            required rows={4} maxLength={512000} /></Field>
          <button className={button + " mt-3"} disabled={busy}>Import snapshot</button>
          {boardSuggestions.length > 0 && <ul className="mt-3">
            {boardSuggestions.map((source) => <li key={source.adapter + ":" + source.board}>
              <button className="underline" type="button" disabled={busy} onClick={() => void run(async () => {
                await request("sources", "PUT", source);
                await loadDiscovery(0);
                setBoardSuggestions((old) => old.filter((entry) => entry !== source));
              })}>Register {source.employer} · {source.adapter} · {source.board}</button>
            </li>)}
          </ul>}
        </form>
        <section className={panel}>
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-xl font-semibold">Discovery status</h2>
            <button className="underline" type="button" disabled={busy}
              onClick={() => void run(() => loadDiscovery(offset))}>Refresh results</button>
          </div>
          <ul className="divide-y divide-[#c8d5cc]">
            {sources.map(({ id, config, health, next_poll, discovered_from }) => <li key={id} className="py-3">
              <p className="font-semibold break-all">{config.employer} · {config.page_url ?
                <a className="underline" href={config.page_url} target="_blank" rel="noopener noreferrer">
                  {config.page_url}
                </a> : config.board}</p>
              {discovered_from && <p className="text-sm break-all">Found on {discovered_from}</p>}
              <p className="text-sm">{health.error ?? (health.count === undefined ?
                "Waiting for first scan" : health.count + " postings at last successful scan")}</p>
              {health.details_verified !== undefined && <p className="text-sm">
                Employer details verified for {health.details_verified} of {health.count}
              </p>}
              {health.notifier_held !== undefined && <p className="text-sm">
                {health.notifier_held} held · {health.notifier_excluded} outside the Canadian inventory
                {" · "}{health.notifier_details_checked} employer lookups this scan
              </p>}
              {health.linked_scan && <p className="text-sm">
                Linked pages checked {health.linked_scan.checked} of {health.linked_scan.available}
                {" · "}{health.linked_scan.blocked} restricted · {health.linked_scan.failed} unreadable
              </p>}
              {config.enabled && <p className="text-sm">Next poll {new Date(next_poll).toLocaleString()}</p>}
              <button className="text-sm underline" type="button" disabled={busy} onClick={() => void run(async () => {
                await request("sources", "PUT", { ...config, enabled: !config.enabled });
                await loadDiscovery(offset);
              })}>{config.enabled ? "Disable" : "Enable"} source</button>
              <ul className="mt-1">{health.suggested_boards?.filter((source) => !sources.some(
                ({ id }) => id === source.adapter + ":" + source.board.toLowerCase(),
              )).map((source) => <li key={source.adapter + ":" + source.board}>
                <button className="text-sm underline" type="button" disabled={busy}
                  onClick={() => void run(async () => {
                    await request("sources", "PUT", source);
                    await loadDiscovery(offset);
                  })}>Register {source.adapter} · {source.board}</button>
              </li>)}</ul>
            </li>)}
          </ul>
          <h3 className="mt-5 font-semibold">Discovered jobs</h3>
          {jobs.length === 0 && <p>No jobs on this page.</p>}
          <ul className="divide-y divide-[#c8d5cc]">
            {jobs.map((job) => <li key={job.id} className="py-3">
              <a href={job.url} className="underline" target="_blank" rel="noopener noreferrer">{job.title}</a>
              <p className="text-sm">{job.employer} · {job.location ?? "Location unavailable"} · {
                job.open ? (job.source_listed === false || job.listing_only ?
                  "Employer status unverified" : "Open") : "Closed"
              }</p>
              {job.source_count > 1 && <p className="text-sm">Listed by {job.source_count} sources</p>}
              <p className="text-sm">Published {job.published_at && Number.isFinite(Date.parse(job.published_at)) ?
                new Date(job.published_at).toLocaleDateString() : "date unknown"}
                {job.first_seen && " · First seen " + new Date(job.first_seen).toLocaleDateString()}</p>
              {job.open && job.application_readiness !== "eligible" &&
                <p className="text-sm">Automation hold · {job.application_readiness.replaceAll("_", " ")}</p>}
              <button className="text-sm underline" type="button" disabled={busy}
                onClick={() => void run(async () => {
                  const result = await request("jobs/" + job.id + "/assessment");
                  setAssessment({ id: job.id, result });
                })}>View compatibility</button>
              {assessment?.id === job.id && <div className="mt-2 rounded bg-[#f2f6f0] p-3 text-sm">
                <p>{assessment.result.status}{assessment.result.error && " · " + assessment.result.error}</p>
                {assessment.result.description && <details className="my-2">
                  <summary>Posting description</summary>
                  <p className="whitespace-pre-wrap break-words">{assessment.result.description}</p>
                </details>}
                {assessment.result.job_version && <form className="my-2"
                  key={assessment.result.job_version} onSubmit={(event) => {
                    event.preventDefault();
                    const values = new FormData(event.currentTarget);
                    void run(async () => {
                      await request("jobs/" + job.id + "/resume-style", "PUT", {
                        version: assessment.result.job_version, source: values.get("style"),
                      });
                      setResume(null);
                      setAssessment({ id: job.id, result: await request("jobs/" + job.id + "/assessment") });
                    }, "Résumé layout saved. The worker will generate the new version.");
                  }}>
                  <Field label="LaTeX style for this job"><textarea className={field} name="style"
                    rows={3} maxLength={1000} defaultValue={assessment.result.resume_style ?? ""} /></Field>
                  <button type="submit" className="underline" disabled={busy}>Save and regenerate résumé</button>
                </form>}
                {assessment.result.job_version && <form className="my-2" onSubmit={(event) => {
                  event.preventDefault();
                  const values = new FormData(event.currentTarget);
                  void run(async () => {
                    await request("jobs/" + job.id + "/assessment/feedback", "POST", {
                      job_version: assessment.result.job_version, rating: values.get("rating"),
                    });
                  }, "Assessment feedback recorded.");
                }}>
                  <Field label="Assessment feedback"><select className={field} name="rating">
                    <option value="useful">Useful</option><option value="missed_evidence">Missed evidence</option>
                    <option value="incorrect_requirement">Incorrect requirement</option>
                    <option value="filtered_out">Should have been assessed</option>
                  </select></Field>
                  <button type="submit" className="underline" disabled={busy}>Record feedback</button>
                </form>}
                {assessment.result.assessment && <>
                  {assessment.result.assessment.model?.startsWith("local-evidence-") &&
                    <p className="text-sm">Local evidence match</p>}
                  <p>Score {assessment.result.assessment.score ?? "unavailable"} · Eligibility {assessment.result.assessment.eligibility}</p>
                  {assessment.result.assessment.preference_fit != null &&
                    <p>Preference fit {assessment.result.assessment.preference_fit}%</p>}
                  {assessment.result.assessment.fallback_reason && <p>
                    Local matching used because {assessment.result.assessment.fallback_reason.toLowerCase()}.
                  </p>}
                  <ul className="mt-2 space-y-2">
                    {assessment.result.assessment.requirements.map((requirement) =>
                      <li key={requirement.quote}>
                        <p className="font-semibold">{requirement.quote}</p>
                        <p>{requirement.priority} · {requirement.level} · {requirement.rationale}</p>
                        {requirement.evidence_ids.map((id) => <p key={id}>
                          Evidence · {bank.records.find((row) => row.id === id)?.title ?? id}
                        </p>)}
                        {requirement.evidence_quotes?.map((excerpt, index) =>
                          <blockquote key={index} className="border-l pl-2">{excerpt.text}</blockquote>)}
                      </li>)}
                  </ul>
                </>}
                {assessment.result.resume && <div className="mt-3 border-t border-[#c8d5cc] pt-3">
                  <p>Résumé · {assessment.result.resume.error ?? assessment.result.resume.status}</p>
                  {assessment.result.resume.status === "held" && <button className="underline"
                    disabled={busy} onClick={() => void run(async () => {
                      const path = "jobs/" + job.id;
                      await request(path + "/artifacts/" + assessment.result.resume!.id + "/retry", "POST");
                      setAssessment({ id: job.id, result: await request(path + "/assessment") });
                    }, "Résumé queued for retry.")}>Retry résumé generation</button>}
                  {assessment.result.resume.status === "ready" && <button className="underline"
                    disabled={busy} onClick={() => void run(() => previewResume(job.id, assessment.result.resume!.id))}>
                    Preview PDF and LaTeX
                  </button>}
                  {resume?.id === assessment.result.resume.id && <div className="mt-2 grid gap-3 sm:grid-cols-2">
                    <iframe src={resume.pdf} title="Compiled résumé PDF" className="min-h-80 w-full bg-white" />
                    <pre className="max-h-80 overflow-auto whitespace-pre-wrap bg-white p-3">{resume.tex}</pre>
                    <a className="underline" href={resume.pdf} download="resume.pdf">Download PDF</a>
                  </div>}
                  {assessment.result.resume.status === "ready" &&
                    <MaterialPreview key={assessment.result.resume.id} load={(body) =>
                      request("jobs/" + job.id + "/artifacts/" + assessment.result.resume!.id + "/materials",
                        "POST", body)} />}
                </div>}
              </div>}
            </li>)}
          </ul>
          <div className="flex gap-4">
            {offset > 0 && <button className="underline" disabled={busy} onClick={() => void run(() => loadDiscovery(offset - 100))}>Previous page</button>}
            {jobs.length === 100 && <button className="underline" disabled={busy} onClick={() => void run(() => loadDiscovery(offset + 100))}>Next page</button>}
          </div>
        </section>
      </>}
    </>}
  </section>;
}

type MaterialResult = {
  answers: { question: string; status: string; value?: string; reason?: string }[];
};

function MaterialPreview({ load }: {
  load: (body: { questions: { question: string }[] }) => Promise<MaterialResult>;
}) {
  const [questions, setQuestions] = useState("");
  const [result, setResult] = useState<MaterialResult | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  return <form className="mt-4 space-y-2" onSubmit={async (event) => {
    event.preventDefault();
    setError("");
    setResult(null);
    setLoading(true);
    try {
      setResult(await load({
        questions: questions.split("\n").map((line) => line.trim()).filter(Boolean)
          .map((question) => ({ question })),
      }));
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Material preview failed.");
    } finally {
      setLoading(false);
    }
  }}>
    <h4 className="font-semibold">Screening answers</h4>
    <label className="block">Screening questions, one per line
      <textarea rows={3} maxLength={15000} className="block w-full rounded border p-2"
        value={questions} onChange={(event) => setQuestions(event.target.value)} />
    </label>
    <button className="underline" disabled={loading || !questions.trim()}>
      Preview materials
    </button>
    {error && <p role="alert">{error}</p>}
    {result?.answers.map((answer, index) => <div key={index}>
      <p className="font-semibold">{answer.question}</p>
      <p>{answer.status === "held" ? answer.reason : answer.value}</p>
    </div>)}
  </form>;
}
