import CareerBank from "./career-bank";

export const dynamic = "force-dynamic";

type Assessment = {
  job: { title: string; employer: string; location: string };
  findings: Array<{ requirement: string; evidence: { id: string; claim: string } | null }>;
};

async function getAssessment(): Promise<Assessment | null> {
  const api = process.env.API_BASE_URL ?? "http://127.0.0.1:8000";
  try {
    const response = await fetch(new URL("/demo/assessment", api), {
      cache: "no-store",
      signal: AbortSignal.timeout(3000),
    });
    return response.ok ? await response.json() : null;
  } catch {
    return null;
  }
}

export default async function Dashboard() {
  const api = process.env.API_BASE_URL ?? "http://127.0.0.1:8000";
  const mode = await fetch(new URL("/mode", api), {
    cache: "no-store", signal: AbortSignal.timeout(3000),
  }).then((response) => response.ok ? response.json() : null).catch(() => null);
  const assessment = mode?.mode === "demo" ? await getAssessment() : null;
  return (
    <main className="mx-auto max-w-4xl px-6 pb-16">
      <header className="mb-12 flex items-center justify-between border-b border-[#c8d5cc] py-6">
        <span className="text-lg font-semibold">Career Agent</span>
        <span className="text-sm text-[#365e4e]">
          {mode?.mode === "demo" ? "Demo mode" : mode ? "Live discovery · Dry run" : "Offline"}
        </span>
      </header>
      {mode?.owner_configured && <CareerBank canDiscover={mode.mode === "live_dry_run"}
        canUseAIImports={mode.ai_import_enabled === true} />}
      {mode?.mode === "demo" && <>
      <h1 className="mb-7 font-serif text-4xl sm:text-5xl">Job assessment</h1>
      {assessment ? (
        <section aria-labelledby="job-title" className="overflow-hidden rounded-xl border border-[#c8d5cc] bg-white">
          <div className="bg-[#193830] p-6 text-white sm:p-8">
            <h2 id="job-title" className="text-2xl font-semibold">{assessment.job.title}</h2>
            <p className="mt-1 text-[#d0e4da]">{assessment.job.employer} · {assessment.job.location}</p>
          </div>
          <ul className="divide-y divide-[#dce5df]">
            {assessment.findings.map(({ requirement, evidence }) => (
              <li key={requirement} className="grid gap-1 px-6 py-5 sm:grid-cols-[10rem_1fr] sm:px-8">
                <span className="font-semibold">{requirement}</span>
                <span className="text-[#365e4e]">{evidence?.claim ?? "No matching evidence in the sample profile"}</span>
              </li>
            ))}
          </ul>
        </section>
      ) : (
        <p role="status" className="rounded-xl border border-[#c8d5cc] bg-white p-6">
          The assessment API is unavailable. Start the API and reload this page.
        </p>
      )}
      </>}
      {!mode && <p role="status">The Career Agent API is unavailable.</p>}
    </main>
  );
}
