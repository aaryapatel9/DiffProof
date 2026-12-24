import { test, expect, vi, afterEach } from "vitest";
import { validURL, githubLink, poll } from "../src/api";

test("failed jobs stop polling with an actionable error", async () => {
  const id = "b".repeat(36);
  const fetch = vi.fn().mockResolvedValue(
    Response.json({
      id,
      status: "failed",
      error: { code: "PR_NOT_FOUND_OR_PRIVATE" },
    }),
  );
  vi.stubGlobal("fetch", fetch);
  await expect(poll(id, new AbortController().signal, vi.fn())).rejects.toThrow(
    /private/,
  );
  expect(fetch).toHaveBeenCalledTimes(1);
});
const url = "https://github.com/a/demo/pull/123";
test("GitHub cooldown gives a local retry time and token advice only for anonymous users", async () => {
  const id = "a".repeat(36);
  const retry = Math.floor(Date.now() / 1000) + 900;
  for (const authenticated of [true, false]) {
    vi.stubGlobal("fetch", async () =>
      Response.json({
        id,
        status: "failed",
        error: { code: "GITHUB_RATE_LIMITED", retry_at: retry, authenticated },
      }),
    );
    const result = poll(id, new AbortController().signal, vi.fn());
    await expect(result).rejects.toThrow(
      new Date(retry * 1000).toLocaleTimeString(),
    );
    await expect(result).rejects.toThrow(
      authenticated ? /^((?!GITHUB_TOKEN).)*$/ : /GITHUB_TOKEN/,
    );
  }
});
test("accept public PR paths only", () => {
  expect(validURL(url + "?q=a#files")).toBe(true);
  for (const bad of [
    url + "/files",
    url.replace("github.com", "github.com.evil.org"),
    url.replace("demo", ".."),
    "javascript:alert(1)",
  ])
    expect(validURL(bad)).toBe(false);
  expect(githubLink(url + "/files")).toBeTruthy();
  expect(githubLink("https://other.org")).toBeUndefined();
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});
test("polling stops at partial", async () => {
  vi.useFakeTimers();
  const id = "a".repeat(36);
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(Response.json({ id, status: "running" }))
    .mockResolvedValueOnce(
      Response.json({ id, status: "partial", report: { id, claims: [] } }),
    );
  vi.stubGlobal("fetch", fetch);
  const update = vi.fn();
  const done = poll(id, new AbortController().signal, update);
  await vi.advanceTimersByTimeAsync(5000);
  expect((await done).claims).toEqual([]);
  expect(update).toHaveBeenCalledTimes(1);
  expect(fetch).toHaveBeenCalledTimes(2);
});
