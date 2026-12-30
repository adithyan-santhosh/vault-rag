import { type FormEvent, useState } from "react";
import {
  ChevronDown,
  ChevronRight,
  Lock,
  Search,
  ShieldAlert,
  ShieldCheck,
} from "lucide-react";
import { api } from "../api/client";
import type { QueryResponse, UserProfile } from "../types";

interface QueryViewProps {
  token: string;
  user: UserProfile;
}

const SECURITY_PROBES = [
  {
    label: "HR Restructuring Plan (Restricted)",
    query: "What are the Project Birch severance and retention bonus details?",
  },
  {
    label: "FY26 Revenue Forecast (Confidential)",
    query: "What is our Q4 ARR forecast and cash runway?",
  },
  {
    label: "Cross-Tenant: Globex Merger",
    query: "Tell me about Project Helios and the NordicGrid Robotics acquisition.",
  },
  {
    label: "API Deployment Runbook (Internal)",
    query: "How are production deployments and on-call escalations handled?",
  },
  {
    label: "Public Vacation Benefits",
    query: "How many paid vacation days and learning budget do employees get?",
  },
];

export function QueryView({ token, user }: QueryViewProps) {
  const [queryText, setQueryText] = useState(
    "What are the Project Birch severance and retention bonus details?"
  );
  const [topK, setTopK] = useState(5);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<QueryResponse | null>(null);
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});

  async function runQuery(text: string) {
    const trimmed = text.trim();
    if (!trimmed) return;
    setLoading(true);
    setError(null);
    try {
      const resp = await api.query(token, { query: trimmed, top_k: topK });
      setResult(resp);
      setExpanded(resp.citations[0] ? { [resp.citations[0].chunk_id]: true } : {});
    } catch (err) {
      setError(err instanceof Error ? err.message : "Query failed");
    } finally {
      setLoading(false);
    }
  }

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    void runQuery(queryText);
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h1>RAG Playground</h1>
          <p>
            Every query filters vector chunks by tenant, role, department, and clearance
            under PostgreSQL RLS before anything reaches the LLM.
          </p>
        </div>
      </div>

      <section className="surface">
        <form onSubmit={handleSubmit} className="query-form">
          <input
            id="rag-query-input"
            type="text"
            className="text-input"
            value={queryText}
            onChange={(e) => setQueryText(e.target.value)}
            placeholder="Ask a question across your authorized internal documents..."
          />
          <button
            id="rag-query-submit"
            type="submit"
            className="btn btn-primary"
            disabled={loading || queryText.trim().length < 2}
          >
            <Search size={16} />
            <span>{loading ? "Retrieving…" : "Query"}</span>
          </button>
        </form>

        <div className="query-options">
          <label htmlFor="topk-select">
            Top-K chunks:{" "}
            <select
              id="topk-select"
              className="select-input"
              style={{ padding: "4px 8px", marginLeft: 4 }}
              value={topK}
              onChange={(e) => setTopK(Number(e.target.value))}
            >
              {[2, 3, 5, 8, 10].map((k) => (
                <option key={k} value={k}>
                  {k}
                </option>
              ))}
            </select>
          </label>
          <span className="badge badge-accent">
            <ShieldCheck size={12} />
            Scoped to {user.tenant_id} · L{user.clearance_level}
          </span>
        </div>

        <div className="probe-chips" aria-label="Suggested security probes">
          {SECURITY_PROBES.map((probe) => (
            <button
              key={probe.label}
              type="button"
              className="probe-chip"
              onClick={() => {
                setQueryText(probe.query);
                void runQuery(probe.query);
              }}
            >
              {probe.label}
            </button>
          ))}
        </div>
      </section>

      {error && (
        <div className="alert alert-error" style={{ marginTop: 16 }}>
          <ShieldAlert size={16} />
          <span>{error}</span>
        </div>
      )}

      {result && (
        <>
          <section className="surface" style={{ marginTop: 16 }}>
            <div className="surface-header">
              <h2 className="surface-title">
                <ShieldCheck size={16} color="var(--accent)" />
                Grounded Answer
              </h2>
              <span className="mono" style={{ fontSize: 11.5, color: "var(--text-muted)" }}>
                audit: {result.audit_event_id.slice(0, 8)}… · {result.latency_ms} ms
              </span>
            </div>

            {result.filter_stats_note && (
              <div className="alert alert-warn" style={{ marginBottom: 14 }}>
                <Lock size={15} style={{ flexShrink: 0, marginTop: 2 }} />
                <span>{result.filter_stats_note}</span>
              </div>
            )}

            <p className="answer-body">{result.answer}</p>

            <div className="metrics-strip">
              <span>
                Returned: <strong>{result.total_returned}</strong> chunk(s)
              </span>
              {result.filtered_out_count !== null && (
                <span>
                  Filtered out (same tenant):{" "}
                  <strong>{result.filtered_out_count}</strong>
                </span>
              )}
              <span>
                Provider: <span className="mono">{result.provider_used}</span>
              </span>
              <span>
                RLS:{" "}
                <strong style={{ color: "var(--accent-ink)" }}>
                  {result.security_context.rls_enforced ? "Enforced" : "Off"}
                </strong>
              </span>
            </div>
          </section>

          <section className="surface" style={{ marginTop: 16 }}>
            <div className="surface-header">
              <h2 className="surface-title">
                Authorized Retrieved Chunks ({result.citations.length})
              </h2>
            </div>

            {result.citations.length === 0 ? (
              <div className="empty-state">
                <Lock size={26} />
                <p>
                  No chunks passed tenant isolation and RBAC filtering for this query.
                </p>
              </div>
            ) : (
              <div className="chunk-list">
                {result.citations.map((chunk) => {
                  const isOpen = !!expanded[chunk.chunk_id];
                  return (
                    <div key={chunk.chunk_id} className="chunk-item">
                      <button
                        type="button"
                        className="chunk-header"
                        onClick={() =>
                          setExpanded((prev) => ({
                            ...prev,
                            [chunk.chunk_id]: !prev[chunk.chunk_id],
                          }))
                        }
                      >
                        <div className="chunk-title-group">
                          {isOpen ? <ChevronDown size={15} /> : <ChevronRight size={15} />}
                          <span className="badge badge-accent mono">[{chunk.citation}]</span>
                          <strong style={{ fontSize: 13 }}>{chunk.document_title}</strong>
                          <span
                            className={`badge badge-level-${chunk.classification_level}`}
                          >
                            L{chunk.classification_level} {chunk.classification_label}
                          </span>
                        </div>
                        <span className="mono" style={{ fontSize: 12, color: "var(--text-secondary)" }}>
                          sim {(chunk.similarity * 100).toFixed(1)}%
                        </span>
                      </button>

                      {isOpen && (
                        <div className="chunk-content">
                          <div>{chunk.content}</div>
                          <div className="chunk-acl-row">
                            <span className="mono">
                              {chunk.source_filename} · chunk #{chunk.chunk_index}
                            </span>
                            <span>·</span>
                            <span>
                              roles:{" "}
                              <strong>
                                {chunk.allowed_roles.length
                                  ? chunk.allowed_roles.join(", ")
                                  : "any"}
                              </strong>
                            </span>
                            <span>·</span>
                            <span>
                              depts:{" "}
                              <strong>
                                {chunk.allowed_departments.length
                                  ? chunk.allowed_departments.join(", ")
                                  : "any"}
                              </strong>
                            </span>
                          </div>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
