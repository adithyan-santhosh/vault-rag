import { useCallback, useEffect, useState } from "react";
import { RefreshCw, ShieldAlert, ShieldCheck } from "lucide-react";
import { api } from "../api/client";
import type { AuditLogEntry, AuditVerifyResponse, UserProfile } from "../types";

interface AuditViewProps {
  token: string;
  user: UserProfile;
}

const ACTION_OPTIONS = [
  { value: "", label: "All actions" },
  { value: "query", label: "query" },
  { value: "document_upload", label: "document_upload" },
  { value: "document_acl_update", label: "document_acl_update" },
  { value: "document_delete", label: "document_delete" },
  { value: "access_denied", label: "access_denied" },
  { value: "auth_login", label: "auth_login" },
];

export function AuditView({ token, user }: AuditViewProps) {
  const [entries, setEntries] = useState<AuditLogEntry[]>([]);
  const [total, setTotal] = useState(0);
  const [actionFilter, setActionFilter] = useState("");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [verifyResult, setVerifyResult] = useState<AuditVerifyResponse | null>(null);
  const [verifying, setVerifying] = useState(false);

  const isAdmin = user.roles.includes("admin");

  const loadLogs = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const resp = await api.listAudit(token, {
        action: actionFilter || undefined,
        search: search || undefined,
        limit: 50,
      });
      setEntries(resp.items);
      setTotal(resp.total);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load audit log");
    } finally {
      setLoading(false);
    }
  }, [token, actionFilter, search]);

  useEffect(() => {
    setVerifyResult(null);
    void loadLogs();
  }, [loadLogs]);

  async function handleVerify() {
    setVerifying(true);
    setError(null);
    try {
      const res = await api.verifyAuditChain(token);
      setVerifyResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Verification failed");
    } finally {
      setVerifying(false);
    }
  }

  return (
    <div>
      <div className="page-header">
        <div>
          <h1>Immutable Audit Log</h1>
          <p>
            Append-only log recording what was retrieved and for whom.{" "}
            {isAdmin
              ? `Showing all events in tenant "${user.tenant_id}".`
              : "Non-admin view is scoped to your own events."}
          </p>
        </div>
        <div style={{ display: "flex", gap: 8 }}>
          <button type="button" className="btn" onClick={() => void loadLogs()}>
            <RefreshCw size={15} />
            <span>Refresh</span>
          </button>
          {isAdmin && (
            <button
              id="btn-verify-chain"
              type="button"
              className="btn btn-primary"
              disabled={verifying}
              onClick={() => void handleVerify()}
            >
              <ShieldCheck size={16} />
              <span>{verifying ? "Verifying…" : "Verify Hash Chain"}</span>
            </button>
          )}
        </div>
      </div>

      {verifyResult && (
        <div
          className={`alert ${verifyResult.verified ? "alert-success" : "alert-error"}`}
          style={{ marginBottom: 14 }}
        >
          {verifyResult.verified ? <ShieldCheck size={16} /> : <ShieldAlert size={16} />}
          <span>
            <strong>{verifyResult.verified ? "Chain Verified:" : "Tampering Detected:"}</strong>{" "}
            {verifyResult.message}
          </span>
        </div>
      )}

      {error && (
        <div className="alert alert-error" style={{ marginBottom: 14 }}>
          <span>{error}</span>
        </div>
      )}

      <section className="surface">
        <div className="surface-header">
          <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
            <select
              aria-label="Filter by action"
              className="select-input"
              value={actionFilter}
              onChange={(e) => setActionFilter(e.target.value)}
            >
              {ACTION_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
            <input
              type="search"
              className="text-input"
              placeholder="Search query, email, resource ID…"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              style={{ minWidth: 240 }}
            />
          </div>
          <span className="mono" style={{ fontSize: 12, color: "var(--text-muted)" }}>
            {total} total event(s)
          </span>
        </div>

        {loading ? (
          <div className="empty-state">Loading audit entries…</div>
        ) : entries.length === 0 ? (
          <div className="empty-state">No audit entries match the current filter.</div>
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Time</th>
                  <th>Actor Snapshot</th>
                  <th>Action</th>
                  <th>Query / Resource</th>
                  <th>Retrieved / Filtered</th>
                  <th>Hash Link</th>
                </tr>
              </thead>
              <tbody>
                {entries.map((entry) => (
                  <tr key={entry.event_id}>
                    <td className="mono" style={{ fontSize: 11.5, whiteSpace: "nowrap" }}>
                      {new Date(entry.created_at).toLocaleString()}
                    </td>
                    <td>
                      <div style={{ fontWeight: 600, fontSize: 12.5 }}>
                        {entry.user_email || "system"}
                      </div>
                      <div style={{ fontSize: 11.5, color: "var(--text-muted)" }}>
                        {entry.roles_snapshot.join(", ")} · {entry.department_snapshot} · L
                        {entry.clearance_snapshot}
                      </div>
                    </td>
                    <td>
                      <span
                        className={`badge ${
                          entry.status === "denied"
                            ? "badge-level-4"
                            : entry.action === "query"
                              ? "badge-accent"
                              : "badge-neutral"
                        }`}
                      >
                        {entry.action}
                      </span>
                    </td>
                    <td style={{ maxWidth: 320 }}>
                      {entry.query_text ? (
                        <div style={{ fontSize: 12.5 }}>{entry.query_text}</div>
                      ) : (
                        <div className="mono" style={{ fontSize: 11.5, color: "var(--text-secondary)" }}>
                          {entry.resource_type || "—"}: {entry.resource_id?.slice(0, 12) || "—"}
                        </div>
                      )}
                      {entry.latency_ms !== null && (
                        <div className="mono" style={{ fontSize: 11, color: "var(--text-muted)" }}>
                          {entry.latency_ms} ms · {entry.provider_used}
                        </div>
                      )}
                    </td>
                    <td className="mono" style={{ fontSize: 12 }}>
                      {entry.action === "query" ? (
                        <div>
                          <div>{entry.retrieved_chunk_ids.length} returned</div>
                          {entry.denied_candidates_count > 0 && (
                            <div style={{ color: "var(--c-conf-ink)" }}>
                              {entry.denied_candidates_count} blocked
                            </div>
                          )}
                        </div>
                      ) : (
                        <span style={{ color: "var(--text-muted)" }}>—</span>
                      )}
                    </td>
                    <td className="mono" style={{ fontSize: 11, color: "var(--text-muted)" }}>
                      <div title={entry.row_hash}>{entry.row_hash.slice(0, 10)}…</div>
                      <div title={entry.prev_hash} style={{ opacity: 0.72 }}>
                        ← {entry.prev_hash === "GENESIS" ? "GENESIS" : `${entry.prev_hash.slice(0, 8)}…`}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
