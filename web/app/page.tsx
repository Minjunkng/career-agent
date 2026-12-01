import CareerBank from "./career-bank";

export const dynamic = "force-dynamic";

export default async function Dashboard() {
  const api = process.env.API_BASE_URL ?? "http://127.0.0.1:8000";
  const mode = await fetch(new URL("/mode", api), {
    cache: "no-store", signal: AbortSignal.timeout(3000),
  }).then((response) => response.ok ? response.json() : null).catch(() => null);
  return (
    <main className="mx-auto max-w-4xl px-6 pb-16">
      <header className="mb-12 flex items-center justify-between border-b border-[#c8d5cc] py-6">
        <span className="text-lg font-semibold">Career Agent</span>
        <span className="text-sm text-[#365e4e]">
          {mode?.mode === "demo" ? "Controlled mode" : mode ? "Live discovery · Dry run" : "Offline"}
        </span>
      </header>
      {mode?.owner_configured && <CareerBank canDiscover={mode.mode === "live_dry_run"}
        canUseAIImports={mode.ai_import_enabled === true} />}
      {mode && !mode.owner_configured && <p role="status">
        Set CAREER_AGENT_OWNER_TOKEN to open your private workspace.
      </p>}
      {!mode && <p role="status">The Career Agent API is unavailable.</p>}
    </main>
  );
}
