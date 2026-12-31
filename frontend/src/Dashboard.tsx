import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { ConsentPortal } from "./ConsentPortal";
import { PortalError, signIn, signOut } from "./consent";
import { field, label, loadDashboard, loadEvents, publish, run, verify,
  type Action, type Feed, type Snapshot } from "./sender";

const routes = {
  overview: "Overview",
  scans: "API Registry & Scans",
  findings: "Findings",
  policies: "Policies",
  consent: "Consent Registry",
  transfers: "Live Transfers",
  proof: "Proof & Audit",
  portal: "Consent portal",
};
type Page = keyof typeof routes;
const pages = Object.keys(routes) as Page[];
function currentPage(): Page {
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
};

function Badge({ value }: { value: string }) {
  const tone = ["deny", "revoked", "expired", "inactive"].includes(value) ? "red" :
    ["clean", "allow", "active", "published", "verified", "resolved"].includes(value) ? "green" : "amber";
  return <span className={"badge " + tone}>{label(value)}</span>;
}

function Panel({ title, children }: { title: string; children: ReactNode }) {
  return <section className="card"><h2>{title}</h2>{children}</section>;
}

function Fields({ names }: { names: string[] }) {
  return <div className="chips">{names.map(name => <code key={name}>{name}</code>)}</div>;
}

function Guide({ data }: { data: Snapshot }) {
  const allowed = data.recent.some(item => item.event.outcome === "allow");
  const denied = (reason: string) => data.recent.some(item => item.event.reason === reason);
  const steps: [string, Page, boolean][] = [
    ["Run baseline", "scans", data.findings.length > 0],
    ["Review policy", "policies", data.policy.status === "published"],
    ["Grant consent", "portal", data.grants.some(g => ["active", "revoked"].includes(g.status))],
    ["Try transfer", "transfers", allowed],
    ["Test wrong purpose", "transfers", denied("PURPOSE_NOT_PERMITTED")],
    ["Re-scan & verify", "proof", data.proof?.status === "clean" && data.proof.audit_verified],
    ["Revoke consent", "portal", data.grants[0]?.status === "revoked"],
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

function Overview({ data }: { data: Snapshot }) {
  const resolved = data.proof?.resolved.length ?? 0;
  const count = data.findings.length;
  return <>
    <div className="metrics">
      <a href="#findings">Baseline findings<strong>{count}</strong><small>{count ? "Undeclared fields" : "Awaiting scan"}</small></a>
      <a href="#consent">Active grants<strong>{data.grants.filter(g => g.status === "active").length}</strong><small>{label(data.policy.purpose)}</small></a>
      <a href="#proof">Resolved findings<strong>{resolved} <em>/ {count}</em></strong><small>{data.proof ? label(data.proof.status) : "Awaiting re-scan"}</small></a>
    </div>
    <div className="columns">
      <Guide data={data} />
      <div className="stack">
        <Panel title="Lending API">
          <div className="row"><code>{data.policy.method} {data.policy.route}</code><Badge value={data.policy.status} /></div>
          <p>Contract v{data.revision} · Case {data.case}</p>
          <h3>{data.policy.status === "draft" ? "Proposed" : "Approved"} field scope</h3>
          <Fields names={data.policy.fields.map(f => field(f.path))} />
          <h3>Baseline exposure</h3>
          {count ? data.findings.map(f => <div className="row rule" key={field(f.path)}>
            <code>{field(f.path)}</code><Badge value={data.proof?.resolved.some(d => field(d.path) === field(f.path)) ? "resolved" : "review"} />
          </div>) : <p>Run the baseline to inspect the response.</p>}
        </Panel>
        <Panel title="Latest transfers">
          {data.recent.length ? data.recent.slice(0, 3).map(({sequence, event}) =>
            <div className="row rule" key={sequence}><span>{label(event.reason)}</span><Badge value={event.outcome} /></div>
          ) : <p>No transfers yet.</p>}
          <a className="link" href="#transfers">View transfers →</a>
        </Panel>
      </div>
    </div>
  </>;
}

function Findings({ data }: { data: Snapshot }) {
  const [filter, setFilter] = useState("");
  const items = data.findings.filter(f => !filter || filter === f.classification);
  return <Panel title="Baseline findings">
    <div className="row">
      <p>Classification uses heuristic confidence bands.</p>
      <label>Classification <select value={filter} onChange={e => setFilter(e.target.value)}>
        <option value="">All</option>
        {[...new Set(data.findings.map(f => f.classification))].map(c => <option key={c} value={c}>{label(c)}</option>)}
      </select></label>
    </div>
    {!items.length && <p>{data.findings.length ? "No matching findings." : "Run a baseline to see findings."}</p>}
    {items.map(f => <details key={field(f.path)}>
      <summary><code>{field(f.path)}</code> · {label(f.classification)} · {f.confidence_band}</summary>
      <p>{label(f.discrepancy)} · {f.observed_type} · {label(f.category)}</p>
      <p>{f.evidence.explanation} {f.evidence.remediation}</p>
    </details>)}
    <a className="link" href="#policies">Review policy →</a>
  </Panel>;
}

function Policies({ data, approve, busy }: { data: Snapshot; approve: () => void; busy: boolean }) {
  const [reviewed, setReviewed] = useState(false);
  const p = data.policy;
  return <Panel title="Field policy">
    <div className="row"><h3>{p.id} · Version {p.version}</h3><Badge value={p.status} /></div>
    <p>{p.partner_id} · {label(p.purpose)} · {p.method} {p.route}</p>
    <p>Required fields must be present and covered by active consent. All other fields default to {p.default_action}.</p>
    {p.fields.map(f => <div className="row rule" key={field(f.path)}>
      <code>{field(f.path)}</code><span>{p.required.some(path => field(path) === field(f.path)) && "Required · "}<Badge value={f.action} /></span>
    </div>)}
    {data.findings.map(f => <div className="row rule" key={field(f.path)}>
      <code>{field(f.path)}</code><span>Default · {p.default_action}</span>
    </div>)}
    {p.status === "draft" && <div className="actions">
      <label><input type="checkbox" disabled={busy || !data.findings.length} checked={reviewed}
        onChange={e => setReviewed(e.target.checked)} /> I reviewed this version and its field rules</label>
      <button disabled={busy || !reviewed || !data.findings.length} onClick={approve}>Publish policy</button>
    </div>}
    {!data.findings.length && <p>Run the baseline before approval.</p>}
    {p.status === "published" && <a className="link" href="#portal">Open consent portal →</a>}
  </Panel>;
}

function Proof({ data, check, disabled }: { data: Snapshot; check: () => void; disabled: boolean }) {
  const proof = data.proof;
  return <Panel title="Matched re-scan">
    <div className="row"><p>Case {data.case} · Contract v{data.revision}</p>
      {proof && <Badge value={proof.status} />}</div>
    {proof ? <>
      {proof.reason && <p>{label(proof.reason)}</p>}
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
    <button className="secondary" disabled={disabled} onClick={check}>Verify audit</button>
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
      if (id !== generation.current) return;
      setData(snapshot);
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
      await run(session, name);
      return "";
    });
  }

  const disabled = busy || stale;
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
          {session && <><button className="secondary" disabled={busy} onClick={() => void refresh(session)}>Refresh</button>
            <button className="secondary" disabled={busy} onClick={() => {
              clear();
              void signOut(session).catch(() => setMessage("Sign-out could not be confirmed."));
            }}>Sign out admin</button></>}
        </div>
      </header>
      <p role="status" className={stale ? "warning" : "notice"}>{message}</p>
      {!session && <form className="card login" onSubmit={login}>
        <h2>Sender sign-in</h2>
        <label>Admin credential<input name="token" type="password" required minLength={43} maxLength={43} autoComplete="off" /></label>
        <button disabled={busy}>Sign in as admin</button>
      </form>}
      {session && data && <div className="stack">
        {page === "overview" && <Overview data={data} />}
        {page === "scans" && <Panel title="Approved API">
          <div className="row"><code>{data.policy.method} {data.policy.route}</code><button disabled={disabled} onClick={() => action("baseline")}>Run baseline</button></div>
          <p>{data.service} · {data.policy.operation_id} · Contract v{data.revision} · Case {data.case}</p>
          <h3>Scan history</h3>
          {!data.runs.length && <p>No scans yet.</p>}
          {data.runs.map(r => <div className="row rule" key={r.id}><span>{r.stage === "raw" ? "Baseline" : "Protected"} · {r.id}</span><Badge value={r.status} />{r.reason_code}</div>)}
          {data.findings.length > 0 && <a className="link" href="#findings">View findings →</a>}
        </Panel>}
        {page === "findings" && <Findings data={data} />}
        {page === "policies" && <Policies key={data.policy.id + ":" + data.policy.version} data={data} busy={disabled} approve={() => void refresh(session, async () => {
          await publish(session, data.policy);
          return "Policy published.";
        })} />}
        {page === "consent" && <Panel title="Subject grants">
          {!data.grants.length && <p>No grants yet.</p>}
          {data.grants.map(g => <article key={g.id} className="rule">
            <div className="row"><strong>{g.partner_id} · {label(g.purpose)} · v{g.version}</strong><Badge value={g.status} /></div>
            <Fields names={g.scope.map(field)} />
            <p>Expires {new Date(g.expires_at).toLocaleString()}</p>
          </article>)}
          <a className="link" href="#portal">Grant or revoke in the consent portal →</a>
        </Panel>}
        <div hidden={page !== "portal"}>
          <ConsentPortal onChange={() => void refresh(session)} />
          <a className="link" href="#transfers">Try transfer →</a>
        </div>
        {page === "transfers" && <Panel title="Partner request">
          <p>{data.policy.partner_id} · {label(data.policy.purpose)}</p>
          <div className="actions">
            <button disabled={disabled || data.policy.status !== "published"} onClick={() => action("transfer")}>Try transfer</button>
            <button className="secondary" disabled={disabled || data.policy.status !== "published"} onClick={() => action("marketing")}>Test wrong purpose</button>
          </div>
          {data.transfer && <div className="result">
            <h3>HTTP {data.transfer.status} · {data.transfer.reason ?? "Allowed"}</h3>
            {data.transfer.fields.length ? <Fields names={data.transfer.fields} /> : <p>No fields released.</p>}
          </div>}
          <a className="link" href="#proof">Re-scan & verify →</a>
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
