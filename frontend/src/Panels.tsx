import type { ReactNode } from "react";
import { label } from "./sender";

export function Badge({ value }: { value: string }) {
  const tone = ["deny", "revoked", "expired", "inactive", "rejected"].includes(value) ? "red" :
    ["clean", "allow", "active", "published", "verified", "resolved", "accepted", "reviewed"].includes(value) ? "green" : "amber";
  return <span className={"badge " + tone}>{label(value)}</span>;
}

export function Panel({ title, children }: { title: string; children: ReactNode }) {
  return <section className="card"><h2>{title}</h2>{children}</section>;
}

export function Fields({ names }: { names: string[] }) {
  return <div className="chips">{names.map(name => <code key={name}>{name}</code>)}</div>;
}
