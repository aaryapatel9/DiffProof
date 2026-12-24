export const base = "/api/v1/analyses";
export type Verdict =
  "SUPPORTED" | "CONTRADICTED" | "INSUFFICIENT_EVIDENCE" | "NOT_VERIFIABLE";
export interface Claim {
  id: string;
  statement: string;
  category: string;
  verdict: Verdict | null;
  reason: string;
  source_quote: string;
  source_field: "title" | "body";
  source_offset: number;
  method: string;
  evidence_ids: string[];
  limitations: string[];
  recommended_action: string | null;
}
export interface Evidence {
  id: string;
  kind: string;
  source_url: string | null;
  excerpt?: string;
  path?: string;
  [key: string]: unknown;
}
export interface Report {
  id: string;
  synthetic: boolean;
  second_pass?: string[];
  status: "completed" | "partial";
  snapshot_id: string;
  retrieved_at: string | null;
  pr: { title: string; pr_url?: string; state?: string; head_sha: string };
  coverage: {
    warnings: string[];
    context_candidates?: number;
    context_files?: number;
    files_reported?: number;
    files_retrieved?: number;
    patches_missing?: string[];
    patches_truncated?: string[];
    patches_incomplete?: string[];
    checks_retrieval: string;
    checks_retrieved?: number;
    files_retrieval?: string;
    legacy_retrieval?: string;
  };
  claims: Claim[];
  evidence: Evidence[];
  disclaimer: string;
  summary: Record<string, number>;
}
export interface Job {
  id: string;
  status: "queued" | "running" | "completed" | "partial" | "failed";
  stage: string;
  processed: number;
  total: number | null;
  report?: Report;
  error?: {
    message: string;
    code: string;
    retry_at?: number;
    authenticated?: boolean;
  };
}
export function validURL(value: string) {
  const match =
    /^https:\/\/github\.com\/[a-zA-Z0-9-]+\/([\w.-]+)\/pull\/[1-9]\d*\/?(?:[?#]\S*)?$/.exec(
      value,
    );
  return (
    value.length <= 2048 &&
    !!match &&
    ![".", ".."].includes(match[1]) &&
    !value.includes("\\")
  );
}
export function githubLink(value?: string | null) {
  if (
    !value ||
    !/^https:\/\/github\.com\/[\w-]+\/[\w.-]+\/pull\/[1-9]\d*(?:\/(?:checks|files))?$/.test(
      value,
    )
  )
    return undefined;
  return value;
}
async function request(path: string, options: RequestInit): Promise<Job> {
  const response = await fetch(base + path, options);
  const data = await response.json().catch(() => null);
  if (!response.ok || !data)
    throw new Error(
      data?.error?.message ||
        "Cannot reach DiffProof. Check that the backend is running.",
    );
  if (!/^[\da-f-]{36}$/i.test(data.id)) throw new Error("Invalid analysis ID.");
  return data;
}
export function submit(url: string | null, signal: AbortSignal) {
  return request(url ? "" : "/sample", {
    method: "POST",
    signal,
    ...(url
      ? {
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ pr_url: url }),
        }
      : {}),
  });
}
export function retryFailed(id: string, signal: AbortSignal) {
  return request("/" + encodeURIComponent(id) + "/retry", {
    method: "POST",
    signal,
  });
}
export const errors: Record<string, string> = {
  LLM_RATE_LIMITED:
    "Groq reached its usage limit. Wait for the quota to reset before retrying.",
  LLM_INVALID_OUTPUT:
    "Groq returned an invalid response. Retry the affected claims.",
  LLM_UNAVAILABLE: "Groq did not respond. Try again shortly.",
  LLM_HTTP_401: "Groq rejected the API key. Check the backend configuration.",
  LLM_HTTP_400:
    "Groq rejected the request. Check the configured model and input limits.",
  PR_NOT_FOUND_OR_PRIVATE:
    "This pull request is private or could not be found.",
  GITHUB_RATE_LIMITED:
    "GitHub rate limit reached. Wait a minute before retrying.",
  GITHUB_UNAUTHORIZED:
    "GitHub rejected the token. Check GITHUB_TOKEN in backend/.env and restart the backend.",
  LLM_ERROR:
    "The AI provider could not complete extraction. Check the backend key and provider quota.",
  SNAPSHOT_CHANGED:
    "The pull request changed during collection. Run the analysis again.",
  DEADLINE_EXCEEDED: "Analysis timed out. Try a smaller pull request.",
};
export async function poll(
  id: string,
  signal: AbortSignal,
  update: (job: Job) => void,
) {
  if (!/^[\da-f-]{36}$/i.test(id)) throw new Error("Invalid analysis ID.");
  while (true) {
    const job = await request("/" + id, { signal });
    if (
      job.status === "failed" &&
      job.error?.code === "GITHUB_RATE_LIMITED" &&
      job.error.retry_at
    ) {
      const retry = new Date(job.error.retry_at * 1000);
      const when =
        retry.getTime() > Date.now()
          ? "Retry after " + retry.toLocaleTimeString() + " local time."
          : "The wait is over. Run the analysis again.";
      const hint = job.error.authenticated
        ? ""
        : " For a higher limit, set a read-only GITHUB_TOKEN in backend/.env and restart the backend.";
      throw new Error("GitHub rate limit reached. " + when + hint);
    }
    if (job.status === "failed")
      throw new Error(
        errors[job.error?.code || ""] ||
          job.error?.message ||
          "Analysis failed.",
      );
    if (job.status === "completed" || job.status === "partial") {
      if (
        !job.report ||
        job.report.id !== id ||
        !Array.isArray(job.report.claims)
      )
        throw new Error("Missing report data.");
      return job.report;
    }
    if (!["queued", "running"].includes(job.status))
      throw new Error("Unknown job status.");
    update(job);
    await new Promise<void>((resolve, reject) => {
      const cancel = () => {
        clearTimeout(timer);
        reject(signal.reason);
      };
      const timer = setTimeout(() => {
        signal.removeEventListener("abort", cancel);
        resolve();
      }, 1300);
      if (signal.aborted) cancel();
      else signal.addEventListener("abort", cancel, { once: true });
    });
  }
}
