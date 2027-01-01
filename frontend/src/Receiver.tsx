import { useEffect, useRef, useState, type FormEvent } from "react";
import { request, PortalError } from "./consent";
import { Badge, Fields, Panel } from "./Panels";
import { field, label, type Event } from "./sender";

const pages = {
  overview: "Receiver overview",
  manifest: "Manifest",
  incoming: "Incoming transfers",
  quarantine: "Quarantine",
  audit: "Receiver audit",
};
type Page = keyof typeof pages;
function current(): Page {
  return (Object.keys(pages) as Page[]).find(key => location.hash === "#receiver/" + key) ?? "overview";
}

type Rule = {path: [string]; type: "string"; required: boolean};
interface Manifest {
  sender: string;
  receiver: string;
  purpose: string;
  operation: string;
  route: string;
  fields: Rule[];
}
interface Revision extends Manifest {
  version: number;
  published: boolean;
}
interface Entry extends Event {
  previous_hash: string;
  event_id: string;
  context: { receipt: {
    status: "accepted" | "quarantined" | "rejected" | "reviewed";
    verified: boolean;
    manifest_version: number | null;
    review_of: string | null;
    note?: string;
    resolution?: "kept_withheld";
    reviewer_id?: string;
  }};
}
interface Head { sequence: number; current_hash: string; chain_id: string }
interface Feed { head: Head; items: Entry[] }
const api = <T,>(path: string, session: string, body?: object) =>
  request<T>("receiver/" + path, session, body);
const receipt = (entry: Entry) => entry.context.receipt;

function ManifestEditor({ versions, busy, save, publish }: {
  versions: Revision[]; busy: boolean; save: (draft: Manifest) => void; publish: (version: number) => void;
}) {
  const [fields, setFields] = useState(["name", "loan_status"]);
  const [confirmed, confirm] = useState(false);
  const latest = versions[0];
  const active = versions.find(row => row.published);
  const draft: Manifest = {
    sender: "demo-lender", receiver: "demo-receiver", purpose: "loan_processing",
    operation: "getLoan", route: "/loans/{subject_ref}",
    fields: fields.map(name => ({ path: [name], type: "string", required: true })),
  };
  return <>
    <Panel title="Receiver rules">
      <p>{draft.sender} → {draft.receiver} · {label(draft.purpose)}</p>
      <p>GET {draft.route} · {draft.operation}</p>
      <p>Active manifest {active ? "v" + active.version : "none"}. Each selected field is required. Other fields are withheld.</p>
      <fieldset disabled={busy}><legend>Allowed fields</legend>
        {["name", "loan_status"].map(name => <label className="row rule" key={name}>
          <span><input type="checkbox" checked={fields.includes(name)} onChange={event =>
            setFields(event.target.checked ? [...fields, name] : fields.filter(n => n !== name))} /> {name}</span>
          <span>String · Required</span>
        </label>)}
      </fieldset>
      <button disabled={busy || !fields.length} onClick={() => save(draft)}>Validate and save draft</button>
    </Panel>
    {latest && !latest.published && <Panel title={"Review manifest v" + latest.version}>
      <Fields names={latest.fields.map(f => field(f.path))} />
      <div className="actions">
        <label><input type="checkbox" checked={confirmed} onChange={e => confirm(e.target.checked)} /> I reviewed these required fields</label>
        <button disabled={!confirmed || busy} onClick={() => publish(latest.version)}>Publish manifest</button>
      </div>
    </Panel>}
    <Panel title="Version history">
      {!versions.length && <p>No receiver manifests yet.</p>}
      {versions.map(row => <div className="row rule" key={row.version}>
        <strong>v{row.version}</strong>
        <Fields names={row.fields.map(f => field(f.path))} />
        <Badge value={!row.published ? "draft" : row === active ? "published" : "superseded"} />
      </div>)}
    </Panel>
  </>;
}

function ReviewForm({ busy, save }: { busy: boolean; save: (note: string) => void }) {
  const [note, setNote] = useState("");
  return <div className="actions">
    <label>Review note <select value={note} disabled={busy} onChange={e => setNote(e.target.value)}>
      <option value="">Choose a reason</option>
      <option>Outside approved scope</option>
      <option>Sender policy needs review</option>
      <option>Manifest needs review</option>
    </select></label>
    <button disabled={busy || !note} onClick={() => save(note)}>Keep withheld and resolve</button>
  </div>;
}

function Incoming({ items, review, busy }: { items: Entry[]; review?: (id: string, note: string) => void; busy: boolean }) {
  const entries = items.filter(entry => review ? receipt(entry).status === "quarantined" : receipt(entry).status !== "reviewed");
  return <Panel title={review ? "Withheld fields" : "Incoming transfers"}>
    {!entries.length && <p>{review ? "No quarantined fields." : "No incoming transfers."}</p>}
    {entries.map(entry => {
      const r = receipt(entry);
      const resolution = items.find(item => receipt(item).review_of === entry.event_id);
      const event = entry.event;
      const paths = (action: string) => event.fields.filter(f => f.action === action).map(f => field(f.path));
      return <article className="rule" key={entry.event_id}>
        <div className="row">
          <strong>#{entry.sequence} · {new Date(entry.recorded_at).toLocaleString()}</strong>
          <Badge value={r.status} />
        </div>
        <p>{event.reason} · {r.verified ? "Envelope verified" : "Unverified envelope"}</p>
        {r.verified && <p>Transfer {event.transfer_id} · {label(event.purpose)} · Manifest v{r.manifest_version ?? "—"}</p>}
        <div className="columns">
          <div><h3>Accepted paths</h3>{paths("allow").length ? <Fields names={paths("allow")} /> : "None"}</div>
          <div><h3>Withheld paths</h3>{paths("strip").length ? <Fields names={paths("strip")} /> : "None"}</div>
        </div>
        {resolution ? <p><Badge value="reviewed" /> · Kept withheld · {receipt(resolution).note}
          {" · "}{new Date(resolution.recorded_at).toLocaleString()}</p> :
          review && <ReviewForm busy={busy} save={note => review(entry.event_id, note)} />}
      </article>;
    })}
  </Panel>;
}

function Audit({ feed, busy, verify }: { feed: Feed; busy: boolean; verify: () => void }) {
  const [filter, setFilter] = useState("");
  const items = feed.items.filter(entry => !filter || receipt(entry).status === filter);
  function exportAudit() {
    const link = document.createElement("a");
    const url = URL.createObjectURL(new Blob([JSON.stringify({head: feed.head, filter, items}, null, 2)],
      {type: "application/json"}));
    link.href = url;
    link.download = "receiver-audit.json";
    link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return <Panel title="Independent receiver chain">
    <p>Verified through entry {feed.head.sequence} · Chain {feed.head.chain_id}</p>
    <div className="actions">
      <button disabled={busy} onClick={verify}>Verify receiver audit</button>
      <label>Status <select value={filter} onChange={e => setFilter(e.target.value)}>
        <option value="">All</option>
        {["accepted", "quarantined", "rejected", "reviewed"].map(s => <option key={s}>{s}</option>)}
      </select></label>
      <button disabled={busy} className="secondary" onClick={exportAudit}>Export receiver audit</button>
    </div>
    {!items.length && <p>No matching entries.</p>}
    {items.map(entry => <details key={entry.event_id}>
      <summary>#{entry.sequence} · {entry.event.reason} <Badge value={receipt(entry).status} /></summary>
      <p>Event {entry.event_id}</p>
      {receipt(entry).review_of && <>
        <p>Review of {receipt(entry).review_of} · Kept withheld · {receipt(entry).note}</p>
        <p>Reviewer {receipt(entry).reviewer_id}</p>
      </>}
      {receipt(entry).verified && <p>Transfer {entry.event.transfer_id}</p>}
      <p>Previous {entry.previous_hash}</p><p>Hash {entry.current_hash}</p>
    </details>)}
  </Panel>;
}

export function Receiver({ active }: { active: boolean }) {
  const [page, navigate] = useState(current);
  const [token, session] = useState("");
  const [feed, setFeed] = useState<Feed>();
  const [versions, setVersions] = useState<Revision[]>([]);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [stale, setStale] = useState(false);
  const generation = useRef(0);
  const title = useRef<HTMLHeadingElement>(null);

  function clear() {
    generation.current++;
    session("");
    setFeed(undefined);
    setVersions([]);
    setBusy(false);
    setStale(false);
  }

  useEffect(() => {
    const route = () => {
      navigate(current());
      title.current?.focus();
    };
    window.addEventListener("hashchange", route);
    return () => window.removeEventListener("hashchange", route);
  }, []);

  useEffect(() => {
    if (!token) return;
    const timer = setTimeout(() => {
      clear();
      setMessage("Receiver session expired.");
    }, 900000);
    return () => clearTimeout(timer);
  }, [token]);

  async function refresh(key: string, task?: () => Promise<string>) {
    const id = ++generation.current;
    setBusy(true);
    setMessage("Loading receiver…");
    try {
      const result = task ? await task() : "";
      const [history, entries] = await Promise.all([
        api<Revision[]>("manifests", key), api<Feed>("events", key),
      ]);
      if (id !== generation.current) return;
      setVersions(history);
      setFeed(entries);
      setMessage(result);
      setStale(false);
    } catch (error) {
      if (id !== generation.current) return;
      if (error instanceof PortalError && error.status === 401) {
        clear();
        setMessage("Sign in again as receiver.");
      } else {
        setStale(true);
        setMessage("Receiver data may be stale. Refresh before continuing.");
      }
    } finally {
      if (id === generation.current) setBusy(false);
    }
  }

  useEffect(() => {
    if (active && token) void refresh(token);
  }, [active, token]);

  async function login(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const credential = String(new FormData(event.currentTarget).get("token"));
    event.currentTarget.reset();
    setBusy(true);
    try {
      const result = await api<{access_token: string}>("login", "", {token: credential});
      session(result.access_token);
    } catch {
      setBusy(false);
      setMessage("Check the receiver credential and try again.");
    }
  }

  const disabled = busy || stale;
  const incoming = feed?.items.filter(e => receipt(e).status !== "reviewed") ?? [];
  const count = (status: string) => incoming.filter(e => receipt(e).status === status).length;
  return <div className="stack">
    <div className="row">
      <h2 tabIndex={-1} ref={title}>{pages[page]}</h2>
      {token && <div className="actions">
        <button className="secondary" disabled={busy} onClick={() => void refresh(token)}>Refresh receiver</button>
        <button className="secondary" disabled={busy} onClick={() => {
          clear();
          setMessage("");
          void api("logout", token, {}).catch(() => setMessage("Sign-out could not be confirmed."));
        }}>Sign out receiver</button>
      </div>}
    </div>
    <p role="status" className={stale ? "warning" : "notice"}>{message}</p>
    {!token && <form className="login card" onSubmit={login}>
      <label>Receiver credential<input name="token" type="password" required minLength={43} maxLength={43} autoComplete="off" /></label>
      <button disabled={busy}>Sign in as receiver</button>
    </form>}
    {token && feed && <>
      <div className="actions receiver-tabs" role="navigation" aria-label="Receiver">
        {(Object.keys(pages) as Page[]).map(key => <a key={key} href={"#receiver/" + key}
          aria-current={page === key ? "page" : undefined}>{pages[key]}</a>)}
      </div>
      {page === "overview" && <>
        <div className="metrics">
          {["accepted", "quarantined", "rejected"].map(s => <div key={s}>{label(s)}<strong>{count(s)}</strong></div>)}
        </div>
        <Panel title="Receiver evidence">
          <p>{incoming.filter(e => receipt(e).verified).length} verified envelopes · {incoming.filter(e => e.event.reason === "RECEIVER_MANIFEST_MISMATCH").length} manifest mismatches</p>
          <p>Independent audit verified through entry {feed.head.sequence}.</p>
          <p>Active manifest {versions.find(v => v.published)?.version ?? "none"}</p>
          <a className="link" href="#receiver/manifest">Review manifest →</a>
        </Panel>
      </>}
      {page === "manifest" && <ManifestEditor versions={versions} busy={disabled} key={versions[0]?.version}
        save={draft => void refresh(token, async () => {
          const manifest = await api<Manifest>("manifests/validate", token, draft);
          await api("manifests", token, {manifest, expected_version: versions[0]?.version ?? 0});
          return "Validated and saved draft.";
        })}
        publish={version => void refresh(token, async () => {
          await api("manifests/publish", token, {expected_version: version});
          return "Published manifest v" + version + ".";
        })} />}
      {page === "incoming" && <Incoming items={feed.items} busy={disabled} />}
      {page === "quarantine" && <Incoming items={feed.items} busy={disabled} review={(event_id, note) => void refresh(token, async () => {
        await api("quarantine/review", token, {event_id, note});
        return "Review recorded. Withheld fields remain withheld.";
      })} />}
      {page === "audit" && <Audit feed={feed} busy={disabled} verify={() => void refresh(token, async () => {
        const head = await api<Head>("audit/verify", token);
        return "Receiver audit verified through entry " + head.sequence + ".";
      })} />}
      <a className="link" href="#transfers">Return to sender transfers →</a>
    </>}
  </div>;
}
