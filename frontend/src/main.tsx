import { createRoot } from "react-dom/client";
import { useEffect, useRef, useState } from "react";
import {
  ArrowRight,
  BookOpen,
  ExternalLink,
  GitPullRequest,
  LoaderCircle,
  LockKeyhole,
  Moon,
  Sun,
  X,
  FlaskConical,
} from "lucide-react";
import "@fontsource-variable/inter";
import "./styles.css";
import {
  submit,
  poll,
  validURL,
  retryFailed,
  type Job,
  type Report,
} from "./api";
import ReportView from "./Report";

const stages: Record<string, string> = {
  queued: "Waiting for analysis",
  fetching: "Fetching GitHub data",
  extracting: "Extracting claims",
  retrieving: "Finding evidence",
  verifying: "Verifying claims",
  reviewing: "Checking additional evidence for unresolved claims",
  waiting:
    "Waiting for Groq quota to reset. Verification will resume automatically",
  finalizing: "Preparing report",
};
function App() {
  const [dark, setDark] = useState(
    () => document.documentElement.style.colorScheme === "dark",
  );
  const themeLabel = dark ? "Switch to light mode" : "Switch to dark mode";
  function toggleTheme() {
    const theme = dark ? "light" : "dark";
    document.documentElement.style.colorScheme = theme;
    setDark(!dark);
    try {
      localStorage.setItem("diffproof.theme", theme);
    } catch {
      // Browsers may disable persistent storage.
    }
  }
  const [url, setUrl] = useState("");
  const [report, setReport] = useState<Report>();
  const [job, setJob] = useState<Job>();
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [invalid, setInvalid] = useState(false);
  const active = useRef<AbortController | null>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  async function start(value: string | null, id?: string, retryId?: string) {
    active.current?.abort();
    const controller = new AbortController();
    active.current = controller;
    const { signal } = controller;
    setBusy(true);
    setInvalid(false);
    setError("");
    setJob(undefined);
    setReport(undefined);
    try {
      const key =
        id ??
        (await (retryId ? retryFailed(retryId, signal) : submit(value, signal)))
          .id;
      if (signal.aborted) return;
      history.replaceState(
        null,
        "",
        value || id || retryId
          ? "?job=" + encodeURIComponent(key)
          : location.pathname,
      );
      const result = await poll(key, signal, setJob);
      if (!signal.aborted) {
        setReport(result);
        if (result.pr.pr_url) setUrl(result.pr.pr_url);
      }
    } catch (e) {
      if (!signal.aborted)
        setError(
          e instanceof TypeError
            ? "Could not connect to the backend. Check your connection and retry."
            : (e as Error).message,
        );
    } finally {
      if (!signal.aborted) setBusy(false);
    }
  }
  useEffect(() => {
    void start(
      null,
      new URLSearchParams(location.search).get("job") || undefined,
    );
    return () => active.current?.abort();
  }, []);
  return (
    <>
      <header>
        <nav className="wrap">
          <a href="/" className="brand">
            <img src="/mark.svg" width="32" alt="" />
            DiffProof
          </a>
          <button className="plain" onClick={() => dialog.current?.showModal()}>
            <BookOpen />
            How it works
          </button>
          <a
            className="repo"
            href="https://github.com/aaryapatel9/DiffProof"
            target="_blank"
            rel="noreferrer"
          >
            GitHub <ExternalLink size={14} />
          </a>
          <button
            className="theme"
            title={themeLabel}
            aria-label={themeLabel}
            onClick={toggleTheme}
          >
            {dark ? <Sun size={18} /> : <Moon size={18} />}
          </button>
        </nav>
      </header>
      <main className="wrap">
        <section className="hero">
          <div>
            <h1>
              Verify pull request claims<span>.</span>
            </h1>
            <p>
              Check what a PR says against its code changes, tests, and CI
              results.
            </p>
            <form
              onSubmit={(e) => {
                e.preventDefault();
                if (!validURL(url.trim())) {
                  setInvalid(true);
                  return;
                }
                void start(url.trim());
              }}
            >
              <label className="entry">
                <GitPullRequest size={20} />
                <input
                  type="text"
                  inputMode="url"
                  spellCheck={false}
                  placeholder="https://github.com/owner/repo/pull/123"
                  aria-label="Public GitHub pull request URL"
                  aria-invalid={invalid}
                  value={url}
                  onChange={(e) => {
                    setUrl(e.target.value);
                    setInvalid(false);
                  }}
                />
              </label>
              <button className="primary" disabled={busy}>
                Analyze PR <ArrowRight />
              </button>
            </form>
            {invalid && (
              <p role="alert">
                Enter a public GitHub pull request URL like
                https://github.com/owner/repo/pull/123.
              </p>
            )}
            <small>
              <LockKeyhole size={14} />
              Public PRs only. PR text and selected code are sent to Groq.
            </small>
          </div>
          <img className="art" src="/proof.svg" alt="" />
        </section>
        {error && (
          <div className="alert" role="alert">
            {error}{" "}
            <button onClick={() => start(null)}>
              <FlaskConical />
              Try sample
            </button>
          </div>
        )}
        {busy && (
          <section role="status" className="loading">
            <LoaderCircle />
            {stages[job?.stage || "queued"]}
            {(job?.stage === "verifying" || job?.stage === "waiting") &&
            job.total != null
              ? " · " + job.processed + " of " + job.total
              : ""}
          </section>
        )}
        {report && (
          <ReportView
            data={report}
            run={start}
            retry={() => start(null, undefined, report.id)}
          />
        )}
      </main>
      <dialog ref={dialog} aria-labelledby="about">
        <button
          className="plain close"
          aria-label="Close"
          onClick={() => dialog.current?.close()}
        >
          <X />
        </button>
        <h2 id="about">How DiffProof works</h2>
        <h3>1. Read a public pull request</h3>
        <p>
          DiffProof collects changed files and CI checks for one commit. It
          never executes the code or posts to GitHub.
        </p>
        <h3>2. Match claims to evidence</h3>
        <p>
          Groq extracts claims from the title and description. Factual checks
          run first. Groq then reviews selected evidence for semantic claims.
          Avoid submitting sensitive material.
        </p>
        <h3>3. Inspect the citations</h3>
        <p>
          Open each claim to compare its source quote and evidence. Missing
          evidence leaves a claim unresolved. Results can be wrong and require
          human review.
        </p>
        <button
          onClick={() => {
            dialog.current?.close();
            setUrl("");
            start(null);
          }}
        >
          Try sample report
        </button>
      </dialog>
    </>
  );
}
createRoot(document.getElementById("root")!).render(<App />);
