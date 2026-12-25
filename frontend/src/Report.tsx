import { useState } from "react";
import {
  CircleCheck,
  CircleX,
  CircleHelp,
  CircleMinus,
  TriangleAlert,
  ChevronDown,
  GitCommitHorizontal,
  GitPullRequest,
  Download,
  RotateCw,
  ExternalLink,
  ListFilter,
  FileCode2,
  FlaskConical,
  ArrowUpRight,
  Paperclip,
} from "lucide-react";
import {
  base,
  githubLink,
  type Claim,
  type Report,
  type Evidence,
} from "./api";
const statuses = {
  SUPPORTED: ["Supported", CircleCheck, "green"],
  CONTRADICTED: ["Contradicted", CircleX, "red"],
  INSUFFICIENT_EVIDENCE: ["Insufficient evidence", CircleHelp, "amber"],
  NOT_VERIFIABLE: ["Not verifiable", CircleMinus, "gray"],
  ERROR: ["Verification error", TriangleAlert, "red"],
} as const;
function pretty(s: string) {
  if (s === "CI") return s;
  return (
    s.charAt(0).toUpperCase() + s.slice(1).toLowerCase().replaceAll("_", " ")
  );
}
function Citation({ item }: { item: Evidence }) {
  const link = githubLink(item.source_url);
  const extra = Object.entries(item).filter(
    ([k, v]) =>
      !["id", "kind", "excerpt", "source_url", "path", "head_sha"].includes(
        k,
      ) && v != null,
  );
  return (
    <section className="citation">
      <div className="row">
        <FileCode2 />
        <strong>
          {item.id} · {item.path || pretty(item.kind)}
        </strong>
        {link && (
          <a className="push" href={link} target="_blank" rel="noreferrer">
            GitHub <ArrowUpRight />
          </a>
        )}
      </div>
      {item.excerpt && (
        <>
          <small>
            {item.kind === "TEST_INVENTORY"
              ? "Static test cases by source line"
              : item.kind === "SOURCE_CONTEXT"
                ? "Verified source context · − Before · + After"
                : "− Before · + After"}
          </small>
          <pre>
            {item.excerpt.split("\n").map((line, i) => (
              <span
                key={i}
                className={
                  line.startsWith("+")
                    ? "green"
                    : line.startsWith("-")
                      ? "red"
                      : ""
                }
              >
                {line}
                {"\n"}
              </span>
            ))}
          </pre>
        </>
      )}
      <dl>
        {extra.map(([key, value]) => (
          <div key={key}>
            <dt>{pretty(key)}</dt>
            <dd>{String(value)}</dd>
          </div>
        ))}
      </dl>
    </section>
  );
}
import { errors } from "./api";
function failure(reason: string) {
  return (
    errors[reason] ||
    "The provider could not verify this claim. Retry after checking the provider configuration."
  );
}
function coverageNotes(c: Report["coverage"]) {
  const warnings: Record<string, string> = {
    claim_limit_reached:
      "Claim limit reached. Additional assertions may be missing from this report.",
    invalid_claim:
      "Some extracted claims could not be matched to eligible PR text.",
    description_truncated: "Only part of the PR description was analyzed.",
    source_redacted: "Potential credentials were removed before extraction.",
  };
  const notes = c.warnings.map((w) => warnings[w] || pretty(w));
  for (const [label, state] of [
    ["Changed files", c.files_retrieval],
    ["CI checks", c.checks_retrieval],
    ["Commit statuses", c.legacy_retrieval],
  ]) {
    if (state && state !== "complete" && state !== "empty")
      notes.push(
        label + " could not be fully retrieved (" + pretty(state) + ").",
      );
  }
  const affected = new Set([
    ...(c.patches_missing || []),
    ...(c.patches_incomplete || []),
    ...(c.patches_truncated || []),
  ]);
  if (affected.size)
    notes.push(
      `Missing or incomplete patches for ${affected.size} ${affected.size === 1 ? "file" : "files"}. Open snapshot coverage for paths.`,
    );
  return notes;
}
function ClaimRow({ claim, items }: { claim: Claim; items: Evidence[] }) {
  const [label, Icon, color] = statuses[claim.verdict || "ERROR"];
  return (
    <details className="claim">
      <summary>
        <span className={"badge " + color}>
          <Icon />
          {label}
        </span>
        <strong>{claim.statement}</strong>
        <span className="type">{pretty(claim.category)}</span>
        <span
          className="attachments"
          aria-label={claim.evidence_ids.length + " citations"}
        >
          <Paperclip />
          {claim.evidence_ids.length}
        </span>
        <ChevronDown className="toggle" />
      </summary>
      <div className="detail">
        <small>
          {claim.id} · {pretty(claim.category)} ·{" "}
          {claim.method === "rule" ? "Rule check" : "Semantic review"}
        </small>
        <h4>
          Original {claim.source_field === "title" ? "title" : "description"}{" "}
          excerpt
        </h4>
        <blockquote>{claim.source_quote}</blockquote>
        <h4>Reason</h4>
        <p>{claim.verdict ? claim.reason : failure(claim.reason)}</p>
        {claim.limitations
          .filter((x) => x !== claim.reason)
          .map((x, i) => (
            <p key={i}>{x}</p>
          ))}
        {claim.recommended_action && (
          <p>Next step — {claim.recommended_action}</p>
        )}
        {items.length === 0 ? (
          <small>No evidence cited</small>
        ) : (
          items.map((item) => <Citation key={item.id} item={item} />)
        )}
      </div>
    </details>
  );
}
export default function ReportView({
  data: r,
  run,
  retry,
}: {
  data: Report;
  run: (url: string | null) => void;
  retry?: () => void;
}) {
  const [filter, setFilter] = useState("ALL"),
    [category, setCategory] = useState("ALL");
  const link = githubLink(r.pr.pr_url),
    c = r.coverage;
  const rows = r.claims.filter(
    (x) =>
      (filter === "ALL" || filter === (x.verdict || "ERROR")) &&
      (category === "ALL" || x.category === category),
  );
  const categories = [...new Set(r.claims.map((x) => x.category))];
  const options = Object.entries(statuses).filter(
    ([id]) => id !== "ERROR" || r.summary.verification_errors,
  );
  const {
    patches_missing = [],
    patches_incomplete = [],
    patches_truncated = [],
  } = c;
  return (
    <section className="results" aria-label="Analysis results">
      <div className="row reporthead">
        <h2>{r.synthetic ? "Sample report" : "Verification report"}</h2>
        {r.synthetic ? (
          <span className="sample">
            <FlaskConical />
            Synthetic data
          </span>
        ) : (
          <button className="plain" onClick={() => run(null)}>
            View sample
          </button>
        )}
        <div className="actions push">
          <button
            title="Reanalyze"
            aria-label="Reanalyze"
            onClick={() => run(link || null)}
          >
            <RotateCw />
          </button>
          <details
            className="exports"
            onBlur={(e) => {
              if (!e.currentTarget.contains(e.relatedTarget))
                e.currentTarget.open = false;
            }}
            onKeyDown={(e) => {
              if (e.key === "Escape") e.currentTarget.open = false;
            }}
          >
            <summary>
              <Download />
              Export
              <ChevronDown />
            </summary>
            <div>
              {["md", "json"].map((ext) => (
                <a
                  href={base + "/" + r.id + "/report." + ext}
                  key={ext}
                  download
                  onClick={(e) => {
                    e.currentTarget.closest("details")!.open = false;
                  }}
                >
                  {ext === "md" ? "Markdown" : "JSON"}
                </a>
              ))}
            </div>
          </details>
        </div>
      </div>
      {r.status === "partial" && (
        <div className="alert" role="alert">
          <strong>Partial report</strong>
          {coverageNotes(c).map((note) => (
            <p key={note}>{note}</p>
          ))}
          {[
            ...new Set(
              r.claims.filter((c) => !c.verdict).map((c) => failure(c.reason)),
            ),
          ].map((reason) => (
            <p key={reason}>{reason}</p>
          ))}
          {r.summary.verification_errors > 0 && retry && (
            <button onClick={retry}>
              <RotateCw />
              Retry failed claims
            </button>
          )}
          {r.summary.verification_errors > 0 && (
            <span>Verification errors · {r.summary.verification_errors}</span>
          )}
        </div>
      )}
      <div className="panel">
        <div className="overview">
          <div className="row">
            <span className="branch">
              <GitPullRequest size={22} />
            </span>
            <div>
              <h3>{r.pr.title}</h3>
              <div className="meta">
                {link ? (
                  <a href={link} target="_blank" rel="noreferrer">
                    {link.slice(19).replace("/pull/", " #")}{" "}
                    <ExternalLink size={12} />
                  </a>
                ) : (
                  <span>
                    {r.synthetic
                      ? "example/auth-service #123"
                      : "GitHub pull request"}
                  </span>
                )}
                <span>
                  <GitCommitHorizontal />
                  {r.synthetic ? "Sample commit" : r.pr.head_sha.slice(0, 8)}
                </span>
                {r.pr.state && <span>{pretty(r.pr.state)}</span>}
              </div>
            </div>
            <details className="coverage push">
              <summary>
                Snapshot coverage · {c.files_retrieved ?? 0}/
                {c.files_reported ?? "?"}{" "}
                {c.files_reported === 1 ? "file" : "files"} ·{" "}
                {c.checks_retrieved ?? 0}{" "}
                {c.checks_retrieved === 1 ? "check" : "checks"} <ChevronDown />
              </summary>
              <div>
                <b>Snapshot coverage</b>
                {c.context_candidates != null && (
                  <p>
                    Files with verified source context · {c.context_files}/
                    {c.context_candidates}
                  </p>
                )}
                {!!r.second_pass?.length && (
                  <p>
                    Reviewed with additional evidence ·{" "}
                    {r.second_pass.join(", ")}
                  </p>
                )}
                <p>
                  Files · {c.files_retrieval || "Complete"}
                  <br />
                  Checks · {c.checks_retrieval}
                  <br />
                  Legacy status · {c.legacy_retrieval || "N/A"}
                </p>
                <p>
                  Missing patches · {patches_missing.length}
                  <br />
                  Incomplete · {patches_incomplete.length}
                  <br />
                  Truncated · {patches_truncated.length}
                </p>
                {[
                  ...patches_missing,
                  ...patches_truncated,
                  ...patches_incomplete,
                ].map((file, i) => (
                  <div key={i}>{file}</div>
                ))}
                {r.retrieved_at && (
                  <p>{new Date(r.retrieved_at).toLocaleString()}</p>
                )}
                <code>{r.pr.head_sha}</code>
              </div>
            </details>
          </div>
          <div className="totals">
            {options.map(([id, [label, Icon, color]]) => (
              <button
                className={"stat " + color}
                key={id}
                aria-pressed={filter === id}
                onClick={() => setFilter(filter === id ? "ALL" : id)}
              >
                <Icon size={20} />
                <b>
                  {
                    r.summary[
                      id === "ERROR" ? "verification_errors" : id.toLowerCase()
                    ]
                  }
                </b>
                {label}
              </button>
            ))}
          </div>
        </div>
        <div className="row controls">
          <strong>
            Claims <span>{rows.length}</span>
          </strong>
          <div className="push filters">
            <ListFilter />
            <select
              aria-label="Filter by verdict"
              value={filter}
              onChange={(e) => setFilter(e.target.value)}
            >
              <option value="ALL">All verdicts</option>
              {options.map(([id, [label]]) => (
                <option key={id} value={id}>
                  {label}
                </option>
              ))}
            </select>
            <select
              aria-label="Filter by category"
              value={category}
              onChange={(e) => setCategory(e.target.value)}
            >
              <option value="ALL">All categories</option>
              {categories.map((cat) => (
                <option key={cat} value={cat}>
                  {pretty(cat)}
                </option>
              ))}
            </select>
          </div>
        </div>
        {rows.map((claim) => (
          <ClaimRow
            key={claim.id}
            claim={claim}
            items={r.evidence.filter((e) => claim.evidence_ids.includes(e.id))}
          />
        ))}
        {rows.length === 0 && (
          <div className="empty">
            {r.claims.length
              ? "No claims match these filters."
              : "No verifiable claims found. Try a PR with a more detailed description."}
          </div>
        )}
      </div>
      <footer>{r.disclaimer}</footer>
    </section>
  );
}
