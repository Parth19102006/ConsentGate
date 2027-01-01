import { request, type Grant } from "./consent";

export type Path = (string | null)[];
export type Action = "baseline" | "transfer" | "marketing" | "rescan" | "deliver" | "invalid" | "replay";

export interface Policy {
  id: string;
  status: string;
  partner_id: string;
  purpose: string;
  route: string;
  method: string;
  operation_id: string;
  version: number;
  fields: { path: Path; action: string }[];
  required: Path[];
  default_action: string;
}

export interface Finding {
  finding_key: string;
  expected_type: string | null;
  path: Path;
  classification: string;
  confidence_band: string;
  category: string;
  discrepancy: string;
  observed_type: string;
  evidence: { explanation: string; remediation: string };
}

interface Difference {
  path: Path;
  action: string | null;
  finding_key: string;
}

export interface Shape {
  path: Path;
  type: string;
}

export interface Snapshot {
  service: string;
  revision: string;
  case: string;
  subject: string;
  spec_sha256: string;
  documented: Shape[];
  baseline_id: string | null;
  since_grant: number;
  since_sequence: number;
  recent: Event[];
  policy: Policy;
  grants: Grant[];
  runs: { id: string; stage: string; case_id: string; status: string; reason_code: string | null; observed: Shape[] | null }[];
  findings: Finding[];
  proof: null | {
    status: string; reason?: string; audit_verified: boolean; audit_sequence?: number;
    audit_hash?: string; baseline_run: string; protected_run: string;
    fixture_sha256: string; protected_fixture_sha256: string; spec_sha256: string;
    resolved: Difference[]; persists: Difference[]; new: Difference[];
    transfer_id?: string; policy_version: number; consent_version?: number;
  };
  transfer: null | {
    status: number; fields: string[]; reason: string | null; transfer_id: string | null;
    receiver_status: string | null; receiver_reason: string | null; replay_reason: string | null;
  };
}

export interface Event {
  sequence: number;
  recorded_at: string;
  current_hash: string;
  event: {
    transfer_id: string; outcome: string; purpose: string; reason: string; latency_ms: number;
    consent_version: number | null; policy_version: number | null;
    fields: { path: Path; action: string }[];
  };
}

export interface Feed {
  items: Event[];
  next_after: number | null;
}

export const field = (path: Path) => path.map((key, i) => key === null ? "[]" : (i ? "." : "") + key).join("");
export const label = (value: string) => value.replaceAll("_", " ");

export function loadDashboard(session: string) {
  return request<Snapshot>("demo/state", session);
}

export function loadEvents(session: string, after: number, outcome: string) {
  const query = new URLSearchParams({ after: String(after), limit: "5" });
  if (outcome) query.set("outcome", outcome);
  return request<Feed>("audit/events?" + query, session);
}

export function run(session: string, action: Action, data: Snapshot) {
  return request<boolean>("demo/actions", session, { action, case: data.case, spec_sha256: data.spec_sha256 });
}

export function reset(session: string) {
  return request<boolean>("demo/reset", session, { confirm: "fresh synthetic session" });
}

export function versions(session: string, policy: Policy) {
  return request<Policy[]>("policies/" + encodeURIComponent(policy.id) + "/versions", session);
}

export function publish(session: string, policy: Policy) {
  return request<Policy>("policies/" + encodeURIComponent(policy.id) + "/publish", session,
    { expected_version: policy.version });
}

export function verify(session: string) {
  return request<{sequence: number; current_hash: string}>("audit/verify", session);
}
