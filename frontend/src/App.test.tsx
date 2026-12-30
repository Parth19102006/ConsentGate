import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, expect, it, vi } from "vitest";
import { App, checkHealth } from "./App";

afterEach(() => vi.unstubAllGlobals());

it("announces the initial health check", () => {
  const html = renderToStaticMarkup(<App />);
  expect(html).toContain('role="status"');
  expect(html).toContain("Checking API");
});

it.each([
  [200, "ok", true],
  [503, "ok", false],
  [200, "unexpected", false],
] as const)("checks HTTP %i and status %s", async (status, value, expected) => {
  vi.stubGlobal("fetch", async () => Response.json({ status: value }, { status }));
  expect(await checkHealth()).toBe(expected);
});
