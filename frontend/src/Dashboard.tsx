import { useEffect, useRef, useState, type FormEvent } from "react";
import { ConsentPortal } from "./ConsentPortal";
import { Receiver } from "./Receiver";
import { Badge, Fields, Panel } from "./Panels";
import { PortalError, signIn, signOut } from "./consent";
import { field, label, loadDashboard, loadEvents, publish, run, verify,
  reset, versions, type Action, type Feed, type Snapshot, type Policy, type Shape, type Event } from "./sender";

const routes = {
  overview: "Overview",
  scans: "API Registry & Scans",
  findings: "Findings",
  policies: "Policies",
  consent: "Consent Registry",
  transfers: "Live Transfers",
  proof: "Proof & Audit",
  portal: "Consent portal",
  receiver: "Receiver workspace",
};
type Page = keyof typeof routes;
const pages = Object.keys(routes) as Page[];
function currentPage(): Page {
  if (location.hash.startsWith("#receiver/")) return "receiver";
  return pages.find(key => location.hash === "#" + key) ?? "overview";
}

const icons: Record<Page, string> = {
  overview: "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
  scans: "M3 4h18v6H3z M3 14h18v6H3z M7 7h1 M7 17h1",
  findings: "M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0z M15 15l6 6 M10 7v3 M10 13h.1",
  policies: "M12 2l8 3v6q0 7-8 11-8-4-8-11V5z M8 12l3 3 5-6",
  consent: "M16 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0 M4 21v-2c0-7 16-7 16 0v2",
  transfers: "M3 8h18l-4-4 M21 16H3l4 4",
  proof: "M5 2h10l4 4v16H5z M9 9h6 M9 13h6 M9 17h3",
  portal: "M4 3h13v18H4z M11 12h11l-3-3 M22 12l-3 3",
  receiver: "M3 12h14l-4-4 M17 12l-4 4 M19 3h2v18h-2",
};

function Guide({ data }: { data: Snapshot }) {
  const events = data.recent.filter(item => item.sequence > data.since_sequence);
  const grant = data.grants.find(g => g.version > data.since_grant);
  const allowed = events.some(item => item.event.outcome === "allow" &&
    item.event.consent_version === grant?.version && item.event.transfer_id !== data.proof?.transfer_id);
  const denied = (reason: string) => events.some(item => item.event.reason === reason &&
    item.event.consent_version === grant?.version);
  const steps: [string, Page, boolean][] = [
    ["Run baseline", "scans", data.findings.length > 0],
    ["Review policy", "policies", data.policy.status === "published"],
    ["Grant consent", "portal", !!grant && ["active", "revoked"].includes(grant.status)],
    ["Try transfer", "transfers", allowed],
    ["Test wrong purpose", "transfers", denied("PURPOSE_NOT_PERMITTED")],
    ["Re-scan & verify", "proof", data.proof?.status === "clean" && data.proof.audit_verified && data.proof.consent_version === grant?.version],
    ["Revoke consent", "portal", grant?.status === "revoked"],
    ["Confirm denial", "transfers", denied("CONSENT_REVOKED")],
  ];
  const next = steps.findIndex(([, , done]) => !done);
  return <Panel title="Sender walkthrough">
    <ol className="steps">{steps.map(([name, page, done], i) =>
      <li key={name}><a href={"#" + page} aria-current={i === next ? "step" : undefined}>
        <span aria-hidden="true">{done ? "✓" : i + 1}</span>{name}
        <small>{done ? "Done" : i === next ? "Next →" : ""}</small>
      </a></li>)}</ol>
    {next < 0 && <p className="success">Sender walkthrough complete</p>}
  </Panel>;
}

function Timeline({ events }: { events: Event[] }) {
  const minutes = new Map<number, { allow: number; deny: number }>();
  for (const entry of events.slice().reverse()) {
    const minute = Math.floor(Date.parse(entry.recorded_at) / 60000);
    const totals = minutes.get(minute) ?? { allow: 0, deny: 0 };
    if (entry.event.outcome === "allow") totals.allow++;
    else totals.deny++;
    minutes.set(minute, totals);
  }
  const peak = Math.max(1, ...Array.from(minutes.values(), t => t.allow + t.deny));
  return <Panel title="Transfer outcomes">
    <p>Local time · Active minutes in the latest {events.length} verified events</p>
    {Array.from(minutes, ([minute, totals]) => <div className="timeline" key={minute}>
      <time>{new Date(minute * 60000).toLocaleString([], { dateStyle: "short", timeStyle: "short" })}</time>
      <div className="bars" aria-hidden="true">
        <span style={{width: totals.allow / peak * 100 + "%"}} />
        <span style={{width: totals.deny / peak * 100 + "%"}} />
      </div>
      <span>{totals.allow} allowed · {totals.deny} denied</span>
    </div>)}
    {!events.length && <p>No transfers yet.</p>}
  </Panel>;
}

function isCurrent(data: Snapshot) {
  return data.proof?.audit_verified && data.grants.some(g => g.status === "active" && g.version === data.proof?.consent_version)
    && data.policy.version === data.proof.policy_version && data.policy.status === "published";
}

function Overview({ data, startFresh, disabled }: { data: Snapshot; startFresh: () => void; disabled: boolean }) {
  const [confirm, setConfirm] = useState(false);
  const resolved = new Set(data.proof?.resolved.map(d => d.finding_key));
  const open = data.findings.filter(f => !resolved.has(f.finding_key));
  const withheld = data.recent.flatMap(e => e.event.fields).filter(f => f.action === "strip").length;
  const denied = data.recent.filter(e => e.event.outcome === "deny").length;
  return <>
    <div className="metrics">
      <a href="#scans">Monitored operations<strong>{data.policy.operation_id ? 1 : 0}</strong><small>{data.policy.operation_id}</small></a>
      <a href="#findings">Open findings<strong>{open.length}</strong><small>Current baseline · {data.findings.length} found</small></a>
      <a href="#transfers">Denied transfers<strong>{denied}</strong><small>Latest {data.recent.length} events</small></a>
      <a href="#transfers">Withheld fields<strong>{withheld}</strong><small>Strips in latest {data.recent.length} events</small></a>
      <a href="#consent">Active grants<strong>{data.grants.filter(g => g.status === "active").length}</strong><small>{label(data.policy.purpose)}</small></a>
      <a href="#proof">Latest proof<strong className="proof-status">{data.proof ? label(data.proof.status) : "Pending"}</strong><small>{data.proof && !isCurrent(data) ? "Historical · " : ""}{resolved.size} of {data.findings.length} resolved</small></a>
    </div>
    <div className="columns">
      <div className="stack">
        <Guide data={data} />
        <Panel title="Demo Studio">
          <button className="secondary" disabled={disabled} onClick={() => setConfirm(true)}>Reset demo</button>
          {confirm && <div role="group" aria-label="Confirm reset">
            <p>Start a fresh synthetic session with a new draft and empty history. Both roles will sign in again.</p>
            <div className="actions"><button disabled={disabled} onClick={startFresh}>Start fresh session</button>
              <button className="secondary" onClick={() => setConfirm(false)}>Cancel</button></div>
          </div>}
        </Panel>
      </div>
      <div className="stack">
        <Panel title="Lending API">
          <div className="row"><code>{data.policy.method} {data.policy.route}</code><Badge value={data.policy.status} /></div>
          <p>Contract v{data.revision} · Case {data.case}</p>
          <h3>{data.policy.status === "draft" ? "Proposed" : "Approved"} field scope</h3>
          <Fields names={data.policy.fields.map(f => field(f.path))} />
          <h3>Baseline exposure</h3>
          {data.findings.length ? data.findings.map(f => <div className="row rule" key={field(f.path)}>
            <code>{field(f.path)}</code><Badge value={data.proof?.resolved.some(d => field(d.path) === field(f.path)) ? "resolved" : "review"} />
          </div>) : <p>Run the baseline to inspect the response.</p>}
        </Panel>
        <Panel title="Open findings by category">
          {[...new Set(open.map(f => f.category))].map(category =>
            <div key={category} className="row rule">{label(category)} <strong>{open.filter(f => f.category === category).length}</strong></div>)}
          {!open.length && <p>No open findings in this baseline.</p>}
        </Panel>
        <Panel title="Latest transfers">
          {data.recent.length ? data.recent.slice(0, 3).map(({sequence, event}) =>
            <div className="row rule" key={sequence}><span>{label(event.reason)}</span><Badge value={event.outcome} /></div>
          ) : <p>No transfers yet.</p>}
          <a className="link" href="#transfers">View transfers →</a>
        </Panel>
      </div>
    </div>
    <Timeline events={data.recent} />
  </>;
}

function Findings({ data }: { data: Snapshot }) {
  const [filter, setFilter] = useState("");
  const [search, setSearch] = useState("");
  const items = data.findings.filter(f => (!filter || filter === f.classification) &&
    field(f.path).toLowerCase().includes(search.trim().toLowerCase()));
  return <Panel title="Baseline findings">
    <div className="row">
      <p>Classification uses heuristic confidence bands.</p>
      <label>Field path <input type="search" value={search} onChange={e => setSearch(e.target.value)} /></label>
      <label>Classification <select value={filter} onChange={e => setFilter(e.target.value)}>
        <option value="">All</option>
        {[...new Set(data.findings.map(f => f.classification))].map(c => <option key={c} value={c}>{label(c)}</option>)}
      </select></label>
    </div>
    {!items.length && <p>{data.findings.length ? "No matching findings." : "Run a baseline to see findings."}</p>}
    <p>{data.policy.method} {data.policy.route} · Case {data.case}</p>
    {items.map(f => <details key={f.finding_key}>
      <summary><code>{field(f.path)}</code> · {label(f.category)} · {f.confidence_band} confidence
        <Badge value={data.proof?.resolved.some(d => d.finding_key === f.finding_key) ? "verified" : "discovered"} />
      </summary>
      <p>{label(f.classification)} · {label(f.discrepancy)} · Review priority {f.classification === "personal" ? "high" : "review"}</p>
      <div className="columns">
        <div><h3>Documented shape</h3><code>{field(f.path)} · {f.expected_type ?? "Undeclared"}</code></div>
        <div><h3>Observed shape</h3><code>{field(f.path)} · {f.observed_type ?? "Absent"}</code></div>
      </div>
      <h3>Evidence</h3><p>{f.evidence.explanation}</p>
      <h3>Remediation</h3><p>{f.evidence.remediation}</p>
      <a className="link" href="#policies">Policy {data.policy.id} · v{data.policy.version} →</a>
    </details>)}
    <a className="link" href="#policies">Review policy →</a>
  </Panel>;
}

function Policies({ data, approve, busy, history }: { data: Snapshot; approve: () => void; busy: boolean; history: Policy[] }) {
  const [reviewed, setReviewed] = useState(false);
  const p = data.policy;
  return <Panel title="Field policy">
    <div className="row"><h3>{p.id} · Version {p.version}</h3><Badge value={p.status} /></div>
    <p>{p.partner_id} · {label(p.purpose)} · {p.method} {p.route}</p>
    <p>Required fields must be present and covered by active consent. All other fields default to {p.default_action}.</p>
    {p.fields.map(f => <div className="row rule" key={field(f.path)}>
      <code>{field(f.path)}</code><span>{p.required.some(path => field(path) === field(f.path)) && "Required · "}<Badge value={f.action} /></span>
    </div>)}
    <h3>Preview · {data.case}</h3>
    <p>Expected actions on observed fields with full consent. Required fields must pass validation.</p>
    {data.runs.find(r => r.id === data.baseline_id)?.observed?.filter(s => s.path.length).map(s =>
      <div className="row rule" key={field(s.path)}>
        <code>{field(s.path)}</code>
        <Badge value={p.fields.find(f => field(f.path) === field(s.path))?.action ?? p.default_action} />
      </div>)}
    <details><summary>Version history</summary>
      {history.map(row => <div className="row rule" key={row.id}>
        <span>{row.id} · v{row.version}</span><Badge value={row.status} />
        <span>{row.fields.map(f => field(f.path) + " · " + f.action).join(", ")}</span>
      </div>)}
    </details>
    {p.status === "draft" && <div className="actions">
      <label><input type="checkbox" disabled={busy || !data.findings.length} checked={reviewed}
        onChange={e => setReviewed(e.target.checked)} /> I reviewed this version and its field rules</label>
      <button disabled={busy || !reviewed || !data.findings.length} onClick={approve}>Publish policy</button>
    </div>}
    {!data.findings.length && <p>Run the baseline before approval.</p>}
    {p.status === "published" && <a className="link" href="#portal">Open consent portal →</a>}
  </Panel>;
}

function Coverage({ title, fields }: { title: string; fields?: Shape[] | null }) {
  return <div><h3>{title}</h3>
    {fields ? fields.filter(f => f.path.length).map(f =>
      <div className="row rule" key={field(f.path)}><code>{field(f.path)}</code>{f.type}</div>
    ) : <p>Coverage unavailable</p>}
  </div>;
}

function Proof({ data, check, disabled }: { data: Snapshot; check: () => void; disabled: boolean }) {
  const proof = data.proof;
  const baseline = data.runs.find(r => r.id === proof?.baseline_run);
  const protectedRun = data.runs.find(r => r.id === proof?.protected_run);
  const current = !!isCurrent(data);
  function download() {
    const evidence = { proof, baseline, protected: protectedRun, documented: data.documented,
      audit: data.recent.find(r => r.sequence === proof?.audit_sequence), current };
    const url = URL.createObjectURL(new Blob([JSON.stringify(evidence, null, 2)], { type: "application/json" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = "consentgate-proof.json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return <Panel title="Matched re-scan">
    <div className="row"><p>Case {data.case} · Contract v{data.revision}</p>
      {proof && <Badge value={proof.status} />}</div>
    {proof ? <>
      <p>{!proof.audit_verified ? "No verified protected transfer for this comparison." :
        current ? "Current grant and policy match this replay." : "Historical proof · The current grant or policy differs from the replay."}</p>
      {proof.reason && <p>{label(proof.reason)}</p>}
      <div className="columns">
        <Coverage title="Baseline response" fields={baseline?.observed} />
        <Coverage title="Protected response" fields={protectedRun?.observed} />
      </div>
      <div className="metrics compact">
        <div>Resolved<strong>{proof.resolved.length}</strong></div>
        <div>Persists<strong>{proof.persists.length}</strong></div>
        <div>New<strong>{proof.new.length}</strong></div>
      </div>
      {(["resolved", "persists", "new"] as const).map(key => proof[key].map(d =>
        <div key={key + d.finding_key} className="row rule">
          <code>{field(d.path)}</code><span>{d.action || "Review"} · {key}</span>
        </div>))}
      <details><summary>Evidence and transfer link</summary>
        <p>Baseline {proof.baseline_run}</p><p>Protected {proof.protected_run}</p>
        <p>Transfer {proof.transfer_id ?? "Unavailable"}</p>
        <p>Policy v{proof.policy_version} · Consent v{proof.consent_version ?? "—"}</p>
        <p>Contract SHA-256 {proof.spec_sha256}</p>
        <p>Baseline dataset {proof.fixture_sha256}</p><p>Protected dataset {proof.protected_fixture_sha256 ?? "Unavailable"}</p>
        <p>Audit {proof.audit_verified ? "verified" : "unverified"} · Entry {proof.audit_sequence ?? "—"} · {proof.audit_hash}</p>
      </details>
    </> : <p>Re-scan the same case through the gateway after consent is granted.</p>}
    <div className="actions">
      <button className="secondary" disabled={disabled} onClick={check}>Verify audit</button>
      {proof && <button disabled={disabled} className="secondary" onClick={download}>Export redacted proof</button>}
    </div>
  </Panel>;
}

function Events({ feed, page, filter, change }: {
  feed: Feed; page: number[]; filter: string; change: (page: number[], filter: string) => void;
}) {
  return <Panel title="Verified events">
    <div className="row"><label>Outcome <select value={filter} onChange={e => change([0], e.target.value)}>
      <option value="">All</option><option value="allow">Allowed</option><option value="deny">Denied</option>
    </select></label><small>Page {page.length}</small></div>
    {!feed.items.length && <p>No matching transfers.</p>}
    {feed.items.map(({ sequence, current_hash, recorded_at, event: e }) =>
      <details key={sequence}>
        <summary>#{sequence} · {label(e.reason)} <Badge value={e.outcome} /></summary>
        <p>{new Date(recorded_at).toLocaleString()} · {label(e.purpose)} · {e.latency_ms} ms</p>
        <p>Transfer {e.transfer_id}</p>
        <p>Delivered {e.fields.filter(f => f.action !== "strip").length} · Withheld {e.fields.filter(f => f.action === "strip").length} · Masked {e.fields.filter(f => f.action === "mask").length}</p>
        {e.fields.length > 0 && <div className="columns">
          <div><h3>Before filtering</h3><Fields names={e.fields.map(f => field(f.path))} /></div>
          <div><h3>After filtering</h3><Fields names={e.fields.filter(f => f.action !== "strip").map(f => field(f.path))} /></div>
        </div>}
        {e.fields.map(f => <div className="row rule" key={field(f.path)}><code>{field(f.path)}</code>{f.action}</div>)}
        <p>Audit hash {current_hash}</p>
      </details>)}
    <div className="actions">
      <button className="secondary" disabled={page.length === 1} onClick={() => change(page.slice(0, -1), filter)}>Previous</button>
      <button className="secondary" disabled={feed.next_after === null} onClick={() => {
        if (feed.next_after !== null) change([...page, feed.next_after], filter);
      }}>Next</button>
    </div>
  </Panel>;
}

export function Dashboard({ status }: { status: string }) {
  const [page, navigate] = useState(currentPage);
  const [session, setSession] = useState("");
  const [policies, setPolicies] = useState<Policy[]>([]);
  const [portalKey, setPortalKey] = useState(0);
  const [caseId, setCaseId] = useState("");
  const [spec, setSpec] = useState("");
  const [data, setData] = useState<Snapshot>();
  const [feed, setFeed] = useState<Feed>({ items: [], next_after: null });
  const [history, setHistory] = useState([0]);
  const [filter, setFilter] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [stale, setStale] = useState(false);
  const [menu, setMenu] = useState(false);
  const heading = useRef<HTMLHeadingElement>(null);
  const generation = useRef(0);
  const isFeed = page === "transfers" || page === "proof";

  function clear() {
    generation.current++;
    setSession("");
    setData(undefined);
    setPolicies([]);
    setCaseId("");
    setSpec("");
    setHistory([0]);
    setFilter("");
    setFeed({ items: [], next_after: null });
    setBusy(false);
    setStale(false);
  }

  useEffect(() => {
    const onRoute = () => {
      navigate(currentPage());
      setMenu(false);
      heading.current?.focus();
    };
    window.addEventListener("hashchange", onRoute);
    return () => window.removeEventListener("hashchange", onRoute);
  }, []);

  useEffect(() => {
    if (!session) return;
    const timeout = setTimeout(() => {
      clear();
      setMessage("Session expired. Sign in again.");
    }, 15 * 60 * 1000);
    return () => clearTimeout(timeout);
  }, [session]);

  useEffect(() => {
    if (!session || !isFeed || busy || stale) return;
    const id = generation.current;
    const timer = setInterval(() => {
      if (document.hidden) return;
      void loadEvents(session, history.at(-1) ?? 0, filter).then(events => {
        if (id === generation.current) setFeed(events);
      }).catch(() => {
        if (id === generation.current) {
          setStale(true);
          setMessage("Live updates stopped. Refresh to check the latest events.");
        }
      });
    }, 10000);
    return () => clearInterval(timer);
  }, [session, isFeed, busy, stale, history, filter]);

  async function refresh(token: string, task?: () => Promise<string>, cursors = [0], outcome = "") {
    const id = ++generation.current;
    setBusy(true);
    setMessage("Loading…");
    try {
      const result = task ? await task() : "";
      const [snapshot, events] = await Promise.all([
        loadDashboard(token), loadEvents(token, cursors.at(-1) ?? 0, outcome),
      ]);
      const policyHistory = await versions(token, snapshot.policy);
      if (id !== generation.current) return;
      setPolicies(policyHistory);
      setData(snapshot);
      if (!data) {
        setCaseId(snapshot.case);
        setSpec(snapshot.spec_sha256);
      }
      setFeed(events);
      setHistory(cursors);
      setFilter(outcome);
      setStale(false);
      setMessage(result);
    } catch (error) {
      if (id !== generation.current) return;
      if (error instanceof PortalError && error.status === 401) {
        clear();
        setMessage("Sign in again to continue.");
      } else {
        setStale(true);
        setMessage("Data may be stale. Refresh before continuing.");
      }
    } finally {
      if (id === generation.current) setBusy(false);
    }
  }

  async function login(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const token = String(new FormData(event.currentTarget).get("token"));
    event.currentTarget.reset();
    setBusy(true);
    try {
      const admin = await signIn(token, "admin");
      setSession(admin);
      await refresh(admin);
    } catch {
      setBusy(false);
      setMessage("Check the admin credential and try again.");
    }
  }

  function action(name: Action) {
    void refresh(session, async () => {
      if (!data) return "";
      await run(session, name, data);
      return "";
    });
  }

  async function startFresh() {
    setBusy(true);
    setMessage("Preparing fresh session…");
    try {
      await reset(session);
      clear();
      setPortalKey(key => key + 1);
      setMessage("Fresh session ready. Sign in again.");
    } catch {
      setBusy(false);
      setStale(true);
      setMessage("Reset could not be confirmed. Refresh or sign in again.");
    }
  }

  const disabled = busy || stale;
  const scopeSelected = data?.case === caseId && data?.spec_sha256 === spec;
  return <div className="dashboard">
    <aside>
      <div className="brand"><span aria-hidden="true">C</span>ConsentGate
        <button className="menu" aria-expanded={menu} aria-controls="nav" onClick={() => setMenu(!menu)}>Menu</button>
      </div>
      <nav id="nav" aria-label="Sender" className={menu ? "open" : ""}>
        {pages.map(key => <a key={key} href={"#" + key} aria-current={page === key ? "page" : undefined}
          onClick={() => setMenu(false)}>
          <svg aria-hidden="true" viewBox="0 0 24 24"><path d={icons[key]} /></svg>{routes[key]}
        </a>)}
      </nav>
      <div className="environment">Synthetic workspace<br/><small>Local sender demo</small></div>
    </aside>
    <main>
      <header>
        <h1 ref={heading} tabIndex={-1}>{routes[page]}</h1>
        <div className="actions"><span className="health">{status}</span>
          {session && page !== "receiver" && <><button className="secondary" disabled={busy} onClick={() => void refresh(session)}>Refresh</button>
            <button className="secondary" disabled={busy} onClick={() => {
              clear();
              void signOut(session).catch(() => setMessage("Sign-out could not be confirmed."));
            }}>Sign out admin</button></>}
        </div>
      </header>
      <p role="status" className={stale ? "warning" : "notice"}>{page !== "receiver" && message}</p>
      <div hidden={page !== "receiver"}>
        <Receiver active={page === "receiver"} key={portalKey} />
      </div>
      {!session && page !== "portal" && page !== "receiver" && <form className="card login" onSubmit={login}>
        <h2>Sender sign-in</h2>
        <label>Admin credential<input name="token" type="password" required minLength={43} maxLength={43} autoComplete="off" /></label>
        <button disabled={busy}>Sign in as admin</button>
      </form>}
      <div hidden={page !== "portal"}>
        <ConsentPortal key={portalKey} onChange={() => { if (session) void refresh(session); }} />
        {session && <a className="link" href="#transfers">Try transfer →</a>}
      </div>
      {session && data && page !== "receiver" && <div className="stack">
        {page === "overview" && <Overview data={data} startFresh={startFresh} disabled={disabled} />}
        {page === "scans" && <Panel title="Approved API">
          <div className="row"><code>{data.policy.method} {data.policy.route}</code><button disabled={disabled || !scopeSelected} onClick={() => action("baseline")}>Run baseline</button></div>
          <p>{data.service} · Synthetic staging · {data.policy.operation_id}</p>
          <div className="actions">
            <label>Approved specification <select value={spec} onChange={e => setSpec(e.target.value)}>
              <option value="">Select specification</option><option value={data.spec_sha256}>OpenAPI · v{data.revision}</option>
            </select></label>
            <label>Saved case <select value={caseId} onChange={e => setCaseId(e.target.value)}>
              <option value="">Select case</option><option value={data.case}>{data.case}</option>
            </select></label>
            <button className="secondary" disabled={disabled || !scopeSelected || !data.findings.length || data.policy.status !== "published"} onClick={() => action("rescan")}>Run protected scan</button>
          </div>
          <details><summary>Registered contract</summary>
            <p>SHA-256 {data.spec_sha256}</p>
            <Coverage title="Documented response" fields={data.documented} />
          </details>
          <h3>Scan history</h3>
          {!data.runs.length && <p>No scans yet.</p>}
          {data.runs.map(r => <details key={r.id}>
            <summary>{r.stage === "raw" ? "Baseline" : "Protected"} · {r.case_id} <Badge value={r.status} /></summary>
            <p>Run {r.id}</p>
            {r.reason_code && <p>Incomplete · {label(r.reason_code)}</p>}
            <div className="columns"><Coverage title="Documented" fields={data.documented} /><Coverage title="Observed" fields={r.observed} /></div>
          </details>)}
          {data.findings.length > 0 && <a className="link" href="#findings">View findings →</a>}
        </Panel>}
        {page === "findings" && <Findings data={data} />}
        {page === "policies" && <Policies key={data.policy.id + ":" + data.policy.version} data={data} history={policies} busy={disabled} approve={() => void refresh(session, async () => {
          await publish(session, data.policy);
          return "Policy published.";
        })} />}
        {page === "consent" && <Panel title="Subject grants">
          {!data.grants.length && <p>No grants yet.</p>}
          {data.grants.map(g => <article key={g.id} className="rule">
            <div className="row"><strong>{g.partner_id} · {label(g.purpose)} · v{g.version}</strong><Badge value={g.status} /></div>
            <Fields names={g.scope.map(field)} />
            <p>{data.subject} · Notice v{g.notice_version}</p>
            <p>Granted {new Date(g.granted_at).toLocaleString()}</p>
            {g.revoked_at && <p>Revoked {new Date(g.revoked_at).toLocaleString()}</p>}
            <p>Expires {new Date(g.expires_at).toLocaleString()}</p>
          </article>)}
          <a className="link" href="#portal">Grant or revoke in the consent portal →</a>
        </Panel>}
        {page === "transfers" && <Panel title="Partner request">
          <p>{data.policy.partner_id} · {label(data.policy.purpose)}</p>
          <div className="actions">
            <button disabled={disabled || data.policy.status !== "published"} onClick={() => action("transfer")}>Try transfer</button>
            <button className="secondary" disabled={disabled || data.policy.status !== "published"} onClick={() => action("marketing")}>Test wrong purpose</button>
          </div>
          <h3>Receiver handoff</h3>
          <p>Publish a receiver manifest first. Each test requests a fresh authorized transfer.</p>
          <div className="actions">
            <button disabled={disabled || data.policy.status !== "published"} onClick={() => action("deliver")}>Send to receiver</button>
            <button className="secondary" disabled={disabled || data.policy.status !== "published"} onClick={() => action("invalid")}>Test missing envelope</button>
            <button className="secondary" disabled={disabled || data.policy.status !== "published"} onClick={() => action("replay")}>Test replay</button>
          </div>
          {stale && <p>Refresh to confirm the latest transfer result.</p>}
          {!stale && data.transfer && <div className="result">
            <h3>{data.transfer.receiver_status ? "Sender HTTP 200 · Handoff attempted" : "HTTP " + data.transfer.status + " · " + (data.transfer.reason ?? "Allowed")}</h3>
            {data.transfer.receiver_status && <p>Receiver <Badge value={data.transfer.receiver_status} />
              {data.transfer.receiver_reason && " · " + data.transfer.receiver_reason}</p>}
            {data.transfer.replay_reason && <p>Second delivery rejected · {data.transfer.replay_reason}</p>}
            {data.transfer.fields.length ? <Fields names={data.transfer.fields} /> :
              <p>{data.transfer.receiver_status === "unconfirmed" ? "Delivery could not be confirmed." :
                data.transfer.receiver_status ? "No fields accepted by the receiver." : "No fields released."}</p>}
            {data.transfer.transfer_id && <p>Transfer {data.transfer.transfer_id}</p>}
          </div>}
          <div className="actions"><a className="link" href="#proof">Re-scan & verify →</a>
            <a className="link" href="#receiver/incoming">View receiver receipts →</a></div>
        </Panel>}
        {page === "proof" && <>
          <div className="actions"><button disabled={disabled || !data.findings.length || data.policy.status !== "published"} onClick={() => action("rescan")}>Re-scan</button>
            <a className="link" href="#portal">Manage consent →</a></div>
          <Proof data={data} disabled={disabled} check={() => void refresh(session, async () => {
            const head = await verify(session);
            return "Audit verified through entry " + head.sequence + ".";
          })} />
        </>}
        {isFeed && <Events feed={feed} page={history} filter={filter} change={(cursors, outcome) => void refresh(session, undefined, cursors, outcome)} />}
      </div>}
    </main>
  </div>;
}
