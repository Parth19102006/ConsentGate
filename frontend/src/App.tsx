import { useEffect, useState } from "react";

export async function checkHealth(): Promise<boolean> {
  const response = await fetch("/api/health", { signal: AbortSignal.timeout(5000) });
  if (!response.ok) return false;
  const body: unknown = await response.json();
  return typeof body === "object" && body !== null && "status" in body && body.status === "ok";
}

export function App() {
  const [status, setStatus] = useState("Checking API…");

  useEffect(() => {
    let active = true;
    checkHealth()
      .then((ok) => {
        if (active) setStatus(ok ? "API online" : "API unavailable");
      })
      .catch(() => {
        if (active) setStatus("API unavailable");
      });
    return () => { active = false; };
  }, []);

  return (
    <main className="mx-auto max-w-3xl px-6 py-16 text-slate-900">
      <h1 className="text-3xl font-semibold tracking-tight">ConsentGate</h1>
      <p role="status" className="mt-4 text-slate-700">{status}</p>
    </main>
  );
}
