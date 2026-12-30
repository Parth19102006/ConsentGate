import { afterEach, expect, it, vi } from "vitest";
import { grantConsent, loadConsents, PortalError, revokeConsent, signIn, signOut } from "./consent";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

it("uses the subject session for notice, grant, revoke and logout calls", async () => {
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2030-01-01T00:00:00Z"));
  const notice = {
    partner_id: "partner-01", purpose: "loan_processing", notice_version: "1",
    fields: [["name"], ["loan_status"]], text: "Synthetic notice",
  };
  const requests: [string, RequestInit][] = [];
  vi.stubGlobal("fetch", async (url: string, init: RequestInit) => {
    requests.push([url, init]);
    if (url.endsWith("login")) return Response.json({role: "subject", access_token: "synthetic-session"});
    if (url.endsWith("notices")) return Response.json([notice]);
    if (url.endsWith("logout")) return new Response(null, {status: 204});
    return Response.json(init.method === "GET" ? [] : {id: "grant-01"});
  });
  const token = await signIn("synthetic-login");
  const {notices, grants} = await loadConsents(token);
  expect(grants).toEqual([]);
  const grant = await grantConsent(token, notices[0], ["name"], 1);
  await revokeConsent(token, grant.id);
  await signOut(token);
  expect(requests.map(([path]) => path)).toEqual([
    "/api/auth/login", "/api/subject/notices", "/api/subject/consents",
    "/api/subject/consents", "/api/subject/consents/grant-01/revoke", "/api/auth/logout",
  ]);
  expect(requests[0][1].headers).not.toHaveProperty("Authorization");
  for (const [, init] of requests.slice(1)) {
    expect(init.headers).toHaveProperty("Authorization", "Bearer synthetic-session");
    expect(init.credentials).toBe("omit");
    expect(init.cache).toBe("no-store");
  }
  expect(JSON.parse(String(requests[3][1].body))).toEqual({
    partner_id: "partner-01", purpose: "loan_processing", notice_version: "1",
    scope: [["name"]], expires_at: "2030-01-01T01:00:00.000Z",
  });
});

it("rejects a non-subject session and signs it out", async () => {
  const routes: string[] = [];
  vi.stubGlobal("fetch", async (url: string) => {
    routes.push(url);
    return url.endsWith("login")
      ? Response.json({role: "admin", access_token: "synthetic-session"})
      : new Response(null, {status: 204});
  });
  await expect(signIn("synthetic-login")).rejects.toMatchObject({status: 403});
  expect(routes).toEqual(["/api/auth/login", "/api/auth/logout"]);
});

it("returns a generic error without reflecting the response body", async () => {
  vi.stubGlobal("fetch", async () => Response.json({message: "private marker"}, {status: 401}));
  await expect(signIn("synthetic-login")).rejects.toEqual(new PortalError(401));
});
