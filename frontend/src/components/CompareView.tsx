import { type FormEvent, useState } from "react";
import { GitCompareArrows, Lock, ShieldCheck } from "lucide-react";
import { api } from "../api/client";
import type { QueryResponse, UserProfile } from "../types";

interface CompareViewProps {
  personas: UserProfile[];
}

const COMPARE_PRESETS = [
  {
    label: "Engineer vs HR (Restructuring Plan)",
    query: "What are the Project Birch severance and retention bonus details?",
    left: "bob@acme.demo",
    right: "carol@acme.demo",
  },
  {
    label: "Acme Admin vs Globex Admin (Merger Memo)",
    query: "Project Helios NordicGrid Robotics acquisition EUR 140 million",
    left: "alice@acme.demo",
    right: "frank@globex.demo",
  },
  {
    label: "Viewer vs Finance (Q4 Forecast)",
    query: "What is our FY26 ARR forecast and cash runway?",
    left: "eve@acme.demo",
    right: "dave@acme.demo",
  },
];

export function CompareView({ personas }: CompareViewProps) {
  const [queryText, setQueryText] = useState(COMPARE_PRESETS[0].query);
  const [leftEmail, setLeftEmail] = useState(COMPARE_PRESETS[0].left);
  const [rightEmail, setRightEmail] = useState(COMPARE_PRESETS[0].right);
  const [leftResult, setLeftResult] = useState<QueryResponse | null>(null);
  const [rightResult, setRightResult] = useState<QueryResponse | null>(null);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function runCompare(q: string, lEmail: string, rEmail: string) {
    setRunning(true);
    setError(null);
    try {
      const [leftAuth, rightAuth] = await Promise.all([
        api.demoLogin(lEmail),
        api.demoLogin(rEmail),
      ]);
      const [leftRes, rightRes] = await Promise.all([
        api.query(leftAuth.access_token, { query: q, top_k: 5 }),
        api.query(rightAuth.access_token, { query: q, top_k: 5 }),
      ]);
      setLeftResult(leftRes);
      setRightResult(rightRes);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Comparison failed");
    } finally {
      setRunning(false);
    }
  }

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    void runCompare(queryText, leftEmail, rightEmail);
  }

  function renderPanel(label: string, email: string, onEmail: (v: string) => void, res: QueryResponse | null) {
    const persona = personas.find((p) => p.email === email);
    return (
      <div className="compare-panel">
        <div className="field">
          <label>{label}</label>
          <select
            className="select-input"
            value={email}
            onChange={(e) => onEmail(e.target.value)}
          >
            {personas.map((p) => (
              <option key={p.email} value={p.email}>
                [{p.tenant_id}] {p.full_name} — {p.roles.join("/")} · L{p.clearance_level}
              </option>
            ))}
          </select>
        </div>

        {persona && (
          <div className="persona-claims">
            <span
              className={`badge ${
                persona.tenant_id === "globex" ? "badge-tenant-globex" : "badge-tenant-acme"
              }`}
            >
              tenant: {persona.tenant_id}
            </span>
            <span className="badge badge-neutral">dept: {persona.department}</span>
            <span className={`badge badge-level-${persona.clearance_level}`}>
              L{persona.clearance_level} {persona.clearance_label}
            </span>
          </div>
        )}

        {res && (
          <>
            <div
              className={`alert ${res.citations.length > 0 ? "alert-success" : "alert-warn"}`}
              style={{ padding: "8px 12px" }}
            >
              {res.citations.length > 0 ? <ShieldCheck size={15} /> : <Lock size={15} />}
              <span>
                <strong>{res.total_returned}</strong> chunk(s) authorized
                {res.filtered_out_count !== null && res.filtered_out_count > 0
                  ? ` · ${res.filtered_out_count} blocked in tenant`
                  : ""}
              </span>
            </div>

            <p className="answer-body" style={{ fontSize: 13.5 }}>
              {res.answer}
            </p>

            {res.citations.length > 0 && (
              <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
                <span style={{ fontSize: 11.5, fontWeight: 600, color: "var(--text-muted)" }}>
                  CITED SOURCES
                </span>
                {res.citations.map((c) => (
                  <div
                    key={c.chunk_id}
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      gap: 8,
                      fontSize: 12.5,
                      padding: "6px 10px",
                      background: "var(--bg-subtle)",
                      borderRadius: "var(--radius-sm)",
                      border: "1px solid var(--border)",
                    }}
                  >
                    <span>
                      <strong className="mono">[{c.citation}]</strong> {c.document_title}
                    </span>
                    <span className={`badge badge-level-${c.classification_level}`}>
                      L{c.classification_level}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </>
        )}
      </div>
    );
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h1>Isolation Compare</h1>
          <p>
            Run the exact same prompt as two different personas simultaneously to verify
            cross-tenant and role-based filtering side by side.
          </p>
        </div>
      </div>

      <section className="surface">
        <form onSubmit={handleSubmit} className="query-form">
          <input
            type="text"
            className="text-input"
            value={queryText}
            onChange={(e) => setQueryText(e.target.value)}
            placeholder="Enter a prompt to test across two identities..."
          />
          <button
            id="btn-run-compare"
            type="submit"
            className="btn btn-primary"
            disabled={running || personas.length < 2}
          >
            <GitCompareArrows size={16} />
            <span>{running ? "Comparing…" : "Run Side-by-Side"}</span>
          </button>
        </form>

        <div className="probe-chips">
          {COMPARE_PRESETS.map((preset) => (
            <button
              key={preset.label}
              type="button"
              className="probe-chip"
              onClick={() => {
                setQueryText(preset.query);
                setLeftEmail(preset.left);
                setRightEmail(preset.right);
                void runCompare(preset.query, preset.left, preset.right);
              }}
            >
              {preset.label}
            </button>
          ))}
        </div>
      </section>

      {error && (
        <div className="alert alert-error" style={{ marginTop: 14 }}>
          <span>{error}</span>
        </div>
      )}

      <div className="compare-grid">
        {renderPanel("Persona A", leftEmail, setLeftEmail, leftResult)}
        {renderPanel("Persona B", rightEmail, setRightEmail, rightResult)}
      </div>
    </div>
  );
}
