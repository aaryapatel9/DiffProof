// @vitest-environment jsdom
import { cleanup, render, screen, fireEvent } from "@testing-library/react";
import { afterEach, expect, test, vi } from "vitest";
import ReportView from "../src/Report";
import type { Report } from "../src/api";
afterEach(cleanup);
test("partial reports explain retrieval failures and count unique affected paths", () => {
  render(
    <ReportView
      data={{
        ...empty,
        status: "partial",
        coverage: {
          warnings: ["description_truncated"],
          checks_retrieval: "GITHUB_RATE_LIMITED",
          patches_missing: ["a.py"],
          patches_incomplete: ["b.py"],
          patches_truncated: ["b.py"],
        },
      }}
      run={vi.fn()}
    />,
  );
  const alert = screen.getByRole("alert").textContent;
  expect(alert).toContain("part of the PR description");
  expect(alert).toContain("CI checks could not be fully retrieved");
  expect(alert).toContain("patches for 2 files");
});
const empty: Report = {
  id: "1",
  status: "completed",
  snapshot_id: "s",
  synthetic: false,
  retrieved_at: null,
  pr: {
    title: "No assertions",
    head_sha: "a".repeat(40),
    pr_url: "https://github.com/a/b/pull/7",
  },
  coverage: { warnings: [], checks_retrieval: "empty" },
  summary: {
    supported: 0,
    contradicted: 0,
    insufficient_evidence: 0,
    not_verifiable: 0,
  },
  claims: [],
  evidence: [],
  disclaimer: "Example",
};
test("claim caps and additional review are visible", () => {
  render(
    <ReportView
      data={{
        ...empty,
        status: "partial",
        second_pass: ["C002"],
        coverage: {
          ...empty.coverage,
          context_candidates: 3,
          context_files: 2,
          warnings: ["claim_limit_reached"],
        },
      }}
      run={vi.fn()}
    />,
  );
  expect(screen.getByRole("alert").textContent).toContain(
    "Additional assertions",
  );
  expect(
    screen.getByText(/Files with verified source context/).textContent,
  ).toContain("2/3");
  expect(
    screen.getByText(/Reviewed with additional evidence/).textContent,
  ).toContain("C002");
});
test("empty report explains next step and can reanalyze the original URL", () => {
  const run = vi.fn();
  render(<ReportView data={empty} run={run} />);
  expect(screen.getByText(/No verifiable claims found/)).toBeTruthy();
  fireEvent.click(screen.getByLabelText("Reanalyze"));
  expect(run).toHaveBeenCalledWith(empty.pr.pr_url);
});
test("verification failures have their own filter and untrusted text stays literal", () => {
  const data: Report = {
    ...empty,
    status: "partial",
    summary: { ...empty.summary, verification_errors: 1 },
    claims: [
      {
        id: "C001",
        source_field: "title",
        source_offset: 0,
        source_quote: "<script>test</script>",
        statement: "Updates CI",
        method: "semantic",
        reason: "LLM_RATE_LIMITED",
        evidence_ids: [],
        limitations: [],
        recommended_action: null,
        category: "CI",
        verdict: null,
      },
    ],
  };
  const retry = vi.fn();
  const { container } = render(
    <ReportView data={data} run={vi.fn()} retry={retry} />,
  );
  expect(screen.getByRole("alert").textContent).toContain(
    "Groq reached its usage limit",
  );
  fireEvent.click(screen.getByRole("button", { name: "Retry failed claims" }));
  expect(retry).toHaveBeenCalledTimes(1);
  expect(screen.getByRole("alert").textContent).toContain("Partial report");
  fireEvent.change(screen.getByLabelText("Filter by verdict"), {
    target: { value: "ERROR" },
  });
  expect(screen.getByText("Updates CI")).toBeTruthy();
  expect(container.querySelector("script")).toBeNull();
  expect(container.querySelector("blockquote")?.textContent).toBe(
    "<script>test</script>",
  );
});
