import { useEffect, useState } from "react";
import { ConsentPortal } from "./ConsentPortal";
import { Dashboard } from "./Dashboard";
import { request } from "./consent";

export async function checkHealth(): Promise<boolean> {
  const response = await fetch("/api/health", { signal: AbortSignal.timeout(5000) });
  if (!response.ok) return false;
  const body: unknown = await response.json();
  return typeof body === "object" && body !== null && "status" in body && body.status === "ok";
}

export function App() {
  const [status, setStatus] = useState("Checking API…");
  const [demo, setDemo] = useState<boolean | null>(null);

  useEffect(() => {
    let active = true;
    request<boolean>("demo/available", "").then(value => {
      if (active) setDemo(value === true);
    }).catch(() => {
      if (active) setDemo(false);
    });
    checkHealth()
      .then((ok) => {
        if (active) setStatus(ok ? "API online" : "API unavailable");
      })
      .catch(() => {
        if (active) setStatus("API unavailable");
      });
    return () => { active = false; };
  }, []);

  if (demo) return <Dashboard status={status} />;
  if (demo === null) return <p role="status">{status}</p>;
  return (
    <div className="min-h-screen bg-[#f5f7f5] text-[#16352d]">
      <header className="border-b border-emerald-950/10 bg-white">
        <div className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-2 px-6 py-5">
          <h1 className="text-2xl font-bold tracking-tight">ConsentGate</h1>
          <p role="status" className="text-sm text-slate-700">{status}</p>
        </div>
      </header>
      <main><ConsentPortal /></main>
    </div>
  );
}
