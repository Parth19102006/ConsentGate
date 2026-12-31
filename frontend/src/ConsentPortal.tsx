import { useEffect, useState, type FormEvent } from "react";
import {
  grantConsent, loadConsents, PortalError, revokeConsent, signIn, signOut,
  type Grant, type Notice,
} from "./consent";

const primary = "rounded-lg bg-[#115c47] px-5 py-3 font-semibold text-white hover:bg-[#0d4939] disabled:opacity-50";
const secondary = "rounded-lg border border-emerald-900/25 px-4 py-2 font-semibold hover:bg-emerald-50 disabled:opacity-50";
const panel = "rounded-2xl border border-emerald-950/10 bg-white p-6 sm:p-8";
const title = "text-xl font-semibold tracking-tight";
const display = (field: string) => field.replaceAll("_", " ");

function ConsentForm({ notice, busy, submit, decline }: {
  notice: Notice;
  busy: boolean;
  submit: (fields: string[], hours: number) => void;
  decline: () => void;
}) {
  const [fields, setFields] = useState<string[]>([]);
  const [hours, setHours] = useState(1);
  return (
    <form className={panel} onSubmit={event => {
      event.preventDefault();
      submit(fields, hours);
    }}>
      <h3 className={title}>{display(notice.purpose)}</h3>
      <p className="mt-1 text-sm text-slate-600">{notice.partner_id} · Notice {notice.notice_version}</p>
      <p className="mt-5 leading-relaxed">{notice.text}</p>
      <fieldset className="mt-6 space-y-3" disabled={busy}>
        <legend className="font-semibold">Fields to share</legend>
        {notice.fields.map(([field]) => (
          <label key={field} className="flex cursor-pointer items-center gap-3 rounded-lg border border-slate-200 px-4 py-3">
            <input type="checkbox" className="size-5 accent-emerald-800"
              checked={fields.includes(field)} onChange={event => setFields(event.currentTarget.checked
                ? [...fields, field] : fields.filter(item => item !== field))} />
            {display(field)}
          </label>
        ))}
      </fieldset>
      <label className="mt-6 block font-semibold">Consent duration
        <select className="mt-2 block w-full rounded-lg border border-slate-300 bg-white p-3 font-normal"
          value={hours} disabled={busy} onChange={event => setHours(Number(event.currentTarget.value))}>
          <option value={1}>1 hour</option>
          <option value={24}>1 day</option>
          <option value={168}>7 days</option>
        </select>
      </label>
      <button className={primary + " mt-6 w-full"} disabled={busy || !fields.length}>Grant consent</button>
      <button type="button" disabled={busy} className={secondary + " mt-3 w-full"} onClick={() => {
        setFields([]);
        decline();
      }}>Decline</button>
    </form>
  );
}

export function ConsentPortal({ onChange }: { onChange?: () => void }) {
  const [session, setSession] = useState("");
  const [notices, setNotices] = useState<Notice[]>([]);
  const [grants, setGrants] = useState<Grant[]>([]);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");

  function clear() {
    setSession("");
    setGrants([]);
    setNotices([]);
  }

  useEffect(() => {
    if (!session) return;
    const timer = setTimeout(() => {
      clear();
      setMessage("Session expired. Sign in again.");
    }, 15 * 60 * 1000);
    return () => clearTimeout(timer);
  }, [session]);

  async function perform(action: () => Promise<void>) {
    setBusy(true);
    setMessage("");
    try {
      await action();
    } catch (error) {
      if (error instanceof PortalError && error.status === 401) {
        clear();
        setMessage("Check your subject credential and sign in again.");
      } else if (error instanceof PortalError && error.status === 403) {
        setMessage("A subject credential is required.");
      } else if (error instanceof PortalError && error.status === 409) {
        setMessage("An active grant already exists. Refresh to see the latest status.");
      } else {
        setMessage("The request could not be confirmed. Refresh before retrying.");
      }
    } finally {
      setBusy(false);
    }
  }

  function login(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const token = String(new FormData(event.currentTarget).get("token"));
    event.currentTarget.reset();
    void perform(async () => {
      const next = await signIn(token);
      const data = await loadConsents(next);
      setNotices(data.notices);
      setGrants(data.grants);
      setSession(next);
    });
  }

  return (
    <section className={onChange ? "portal" : "mx-auto max-w-5xl px-6 py-10 sm:py-16"} aria-label="Consent portal">
      <div className="flex flex-wrap items-center justify-between gap-4">
        {!onChange && <h2 className="text-3xl font-semibold tracking-tight">Consent portal</h2>}
        {session && <button disabled={busy} className={secondary} onClick={() => {
          clear();
          void perform(() => signOut(session));
        }}>Sign out</button>}
      </div>
      <p role="status" className="my-4 min-h-6 text-sm font-medium text-emerald-900">{message}</p>
      {!session ? (
        <form onSubmit={login} className={panel + " max-w-md"} method="post">
          <label className="block font-medium" htmlFor="credential">Subject credential</label>
          <input id="credential" name="token" type="password" autoComplete="off" required
            minLength={43} maxLength={43} disabled={busy}
            className="mt-2 w-full rounded-lg border border-slate-300 p-3" />
          <button className={primary + " mt-5 w-full"} disabled={busy}>Sign in</button>
        </form>
      ) : (
        <div className="grid items-start gap-6 md:grid-cols-2">
          <section className="space-y-4" aria-label="Available notices">
            {notices.length === 0 && <p>No consent requests available.</p>}
            {notices.map(notice => grants.some(grant => grant.partner_id === notice.partner_id &&
              grant.purpose === notice.purpose && grant.status === "active")
              ? <p key={notice.partner_id} className={panel}>You have an active grant for {notice.partner_id}.</p>
              : <ConsentForm key={notice.partner_id} notice={notice} busy={busy}
                decline={() => setMessage("Declined. No consent was granted.")}
                submit={(fields, hours) => {
                void perform(async () => {
                  const grant = await grantConsent(session, notice, fields, hours);
                  setGrants(current => [grant, ...current]);
                  setMessage("Consent granted.");
                  onChange?.();
                });
              }} />)}
          </section>
          <section className={panel}>
            <div className="flex flex-wrap items-center justify-between gap-4">
              <h3 className={title}>Your grants</h3>
              <button disabled={busy} className={secondary} onClick={() => void perform(async () => {
                const data = await loadConsents(session);
                setGrants(data.grants);
                setNotices(data.notices);
              })}>Refresh</button>
            </div>
            {!grants.length && <p className="mt-5 text-slate-600">No grants yet.</p>}
            {grants.map(grant => (
              <article key={grant.id} className="mt-5 space-y-2 border-t border-slate-200 pt-5">
                <h4 className="font-semibold">{grant.partner_id} · {display(grant.purpose)}</h4>
                <p className="capitalize">{grant.status} · Version {grant.version}</p>
                <p>{grant.scope.map(([field]) => display(field)).join(", ")}</p>
                <p className="text-sm text-slate-600">Granted {new Date(grant.granted_at).toLocaleString()}</p>
                {grant.revoked_at && <p className="text-sm text-slate-600">Revoked {new Date(grant.revoked_at).toLocaleString()}</p>}
                <p className="text-sm text-slate-600">Expiry {new Date(grant.expires_at).toLocaleString()}</p>
                {grant.status === "active" && <button className={secondary} disabled={busy} onClick={() =>
                  void perform(async () => {
                    const revoked = await revokeConsent(session, grant.id);
                    setGrants(current => current.map(row => row.id === revoked.id ? revoked : row));
                    setMessage("Consent revoked.");
                    onChange?.();
                  })
                }>Revoke consent</button>}
              </article>
            ))}
          </section>
        </div>
      )}
    </section>
  );
}
