export interface Notice {
  partner_id: string;
  purpose: string;
  notice_version: string;
  text: string;
  fields: string[][];
}

export interface Grant {
  id: string;
  partner_id: string;
  purpose: string;
  notice_version: string;
  version: number;
  status: "active" | "expired" | "revoked" | "inactive";
  scope: string[][];
  expires_at: string;
  granted_at: string;
  revoked_at: string | null;
}

export class PortalError extends Error {
  constructor(readonly status: number) {
    super("Consent request failed");
  }
}

export async function request<T>(path: string, token: string, body?: object): Promise<T> {
  const response = await fetch("/api/" + path, {
    method: body ? "POST" : "GET",
    headers: {
      ...(token ? { Authorization: "Bearer " + token } : {}),
      ...(body ? { "Content-Type": "application/json" } : {}),
    },
    body: body ? JSON.stringify(body) : undefined,
    cache: "no-store",
    credentials: "omit",
    redirect: "error",
    signal: AbortSignal.timeout(15000),
  });
  if (!response.ok) throw new PortalError(response.status);
  return response.status === 204 ? undefined as T : await response.json() as T;
}

export async function signIn(token: string, expectedRole: "subject" | "admin" = "subject"): Promise<string> {
  const session = await request<{role: string; access_token: string}>("auth/login", "", { token });
  if (session.role !== expectedRole) {
    await signOut(session.access_token);
    throw new PortalError(403);
  }
  return session.access_token;
}

export function signOut(session: string) {
  return request<void>("auth/logout", session, {});
}

export async function loadConsents(session: string) {
  const [notices, grants] = await Promise.all([
    request<Notice[]>("subject/notices", session),
    request<Grant[]>("subject/consents", session),
  ]);
  return { notices, grants };
}

export function grantConsent(session: string, notice: Notice, fields: string[], hours: number) {
  return request<Grant>("subject/consents", session, {
    partner_id: notice.partner_id,
    purpose: notice.purpose,
    notice_version: notice.notice_version,
    scope: fields.map(field => [field]),
    expires_at: new Date(Date.now() + hours * 3600000).toISOString(),
  });
}

export function revokeConsent(session: string, id: string) {
  return request<Grant>("subject/consents/" + encodeURIComponent(id) + "/revoke", session, {});
}
