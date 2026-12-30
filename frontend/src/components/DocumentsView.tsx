import { type FormEvent, useCallback, useEffect, useState } from "react";
import { Edit3, FileText, Plus, Trash2, Upload, X } from "lucide-react";
import { api } from "../api/client";
import {
  CLASSIFICATION_OPTIONS,
  DEPT_OPTIONS,
  type DocumentItem,
  ROLE_OPTIONS,
  type UserProfile,
} from "../types";

interface DocumentsViewProps {
  token: string;
  user: UserProfile;
}

function toggleItem(list: string[], value: string): string[] {
  return list.includes(value) ? list.filter((v) => v !== value) : [...list, value];
}

export function DocumentsView({ token, user }: DocumentsViewProps) {
  const [docs, setDocs] = useState<DocumentItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  // Create form state
  const [showCreate, setShowCreate] = useState(false);
  const [createMode, setCreateMode] = useState<"text" | "file">("text");
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [classLevel, setClassLevel] = useState(Math.min(2, user.clearance_level));
  const [roles, setRoles] = useState<string[]>([]);
  const [depts, setDepts] = useState<string[]>([]);
  const [submitting, setSubmitting] = useState(false);

  // Edit ACL modal
  const [editingDoc, setEditingDoc] = useState<DocumentItem | null>(null);
  const [editLevel, setEditLevel] = useState(2);
  const [editRoles, setEditRoles] = useState<string[]>([]);
  const [editDepts, setEditDepts] = useState<string[]>([]);

  const loadDocs = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const items = await api.listDocuments(token);
      setDocs(items);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load documents");
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    void loadDocs();
    setClassLevel(Math.min(2, user.clearance_level));
  }, [loadDocs, user.clearance_level]);

  async function handleCreate(e: FormEvent) {
    e.preventDefault();
    setSubmitting(true);
    setError(null);
    setSuccess(null);
    try {
      if (createMode === "file") {
        if (!file) {
          throw new Error("Please select a .txt, .md, or .pdf file");
        }
        const fd = new FormData();
        fd.append("file", file);
        fd.append("title", title);
        fd.append("classification_level", String(classLevel));
        fd.append("allowed_roles", roles.join(","));
        fd.append("allowed_departments", depts.join(","));
        await api.uploadDocument(token, fd);
      } else {
        await api.createTextDocument(token, {
          title,
          content,
          classification_level: classLevel,
          allowed_roles: roles,
          allowed_departments: depts,
        });
      }
      setTitle("");
      setContent("");
      setFile(null);
      setRoles([]);
      setDepts([]);
      setShowCreate(false);
      setSuccess("Document chunked, embedded, ACL-tagged, and audit logged.");
      await loadDocs();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setSubmitting(false);
    }
  }

  function openEditModal(doc: DocumentItem) {
    setEditingDoc(doc);
    setEditLevel(doc.classification_level);
    setEditRoles([...doc.allowed_roles]);
    setEditDepts([...doc.allowed_departments]);
  }

  async function handleSaveAcl(e: FormEvent) {
    e.preventDefault();
    if (!editingDoc) return;
    setError(null);
    setSuccess(null);
    try {
      await api.updateDocumentAcl(token, editingDoc.id, {
        classification_level: editLevel,
        allowed_roles: editRoles,
        allowed_departments: editDepts,
      });
      setEditingDoc(null);
      setSuccess("ACL updated atomically across document and all chunks.");
      await loadDocs();
    } catch (err) {
      setError(err instanceof Error ? err.message : "ACL update failed");
    }
  }

  async function handleDelete(doc: DocumentItem) {
    setError(null);
    setSuccess(null);
    try {
      await api.deleteDocument(token, doc.id);
      setSuccess(`Deleted "${doc.title}" and logged the event.`);
      await loadDocs();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed");
    }
  }

  const maxAllowedUploadLevel = user.roles.includes("admin") ? 4 : user.clearance_level;

  return (
    <div>
      <div className="page-header">
        <div>
          <h1>Documents &amp; ACLs</h1>
          <p>
            Showing only documents visible to <strong>{user.full_name}</strong> inside{" "}
            <span className="mono">{user.tenant_id}</span>. Hidden documents are filtered at the
            database row level.
          </p>
        </div>
        <button
          id="btn-toggle-upload"
          type="button"
          className="btn btn-primary"
          onClick={() => setShowCreate((prev) => !prev)}
        >
          {showCreate ? <X size={16} /> : <Plus size={16} />}
          <span>{showCreate ? "Close" : "Add Document"}</span>
        </button>
      </div>

      {error && (
        <div className="alert alert-error" style={{ marginBottom: 14 }}>
          <span>{error}</span>
        </div>
      )}
      {success && (
        <div className="alert alert-success" style={{ marginBottom: 14 }}>
          <span>{success}</span>
        </div>
      )}

      {showCreate && (
        <section className="surface" style={{ marginBottom: 16 }}>
          <div className="surface-header">
            <h2 className="surface-title">
              <Upload size={16} />
              Ingest Document with Access Metadata
            </h2>
            <div className="tab-strip">
              <button
                type="button"
                className={`tab-btn${createMode === "text" ? " active" : ""}`}
                onClick={() => setCreateMode("text")}
              >
                Paste Text
              </button>
              <button
                type="button"
                className={`tab-btn${createMode === "file" ? " active" : ""}`}
                onClick={() => setCreateMode("file")}
              >
                Upload File
              </button>
            </div>
          </div>

          <form onSubmit={handleCreate} className="form-grid">
            <div className="field">
              <label htmlFor="doc-title">Title</label>
              <input
                id="doc-title"
                className="text-input"
                type="text"
                required={createMode === "text"}
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="e.g., Security Incident Playbook"
              />
            </div>

            <div className="field">
              <label htmlFor="doc-classification">Classification Level</label>
              <select
                id="doc-classification"
                className="select-input"
                value={classLevel}
                onChange={(e) => setClassLevel(Number(e.target.value))}
              >
                {CLASSIFICATION_OPTIONS.filter((o) => o.level <= maxAllowedUploadLevel).map(
                  (opt) => (
                    <option key={opt.level} value={opt.level}>
                      {opt.title}
                    </option>
                  )
                )}
              </select>
            </div>

            {createMode === "text" ? (
              <div className="field full">
                <label htmlFor="doc-content">Content (Markdown / Plain Text)</label>
                <textarea
                  id="doc-content"
                  className="textarea-input"
                  rows={5}
                  required
                  value={content}
                  onChange={(e) => setContent(e.target.value)}
                  placeholder="Enter document content to chunk and embed..."
                />
              </div>
            ) : (
              <div className="field full">
                <label htmlFor="doc-file">File (.txt, .md, or .pdf)</label>
                <input
                  id="doc-file"
                  type="file"
                  accept=".txt,.md,.markdown,.pdf"
                  className="text-input"
                  onChange={(e) => setFile(e.target.files?.[0] || null)}
                />
              </div>
            )}

            <div className="field">
              <label>Allowed Roles (empty = any role)</label>
              <div className="chip-toggle-group">
                {ROLE_OPTIONS.map((role) => (
                  <button
                    key={role}
                    type="button"
                    className={`chip-toggle${roles.includes(role) ? " selected" : ""}`}
                    onClick={() => setRoles((prev) => toggleItem(prev, role))}
                  >
                    {role}
                  </button>
                ))}
              </div>
            </div>

            <div className="field">
              <label>Allowed Departments (empty = any dept)</label>
              <div className="chip-toggle-group">
                {DEPT_OPTIONS.map((dept) => (
                  <button
                    key={dept}
                    type="button"
                    className={`chip-toggle${depts.includes(dept) ? " selected" : ""}`}
                    onClick={() => setDepts((prev) => toggleItem(prev, dept))}
                  >
                    {dept}
                  </button>
                ))}
              </div>
            </div>

            <div className="field full" style={{ flexDirection: "row", justifyContent: "flex-end", gap: 8 }}>
              <button
                type="button"
                className="btn"
                onClick={() => setShowCreate(false)}
              >
                Cancel
              </button>
              <button type="submit" className="btn btn-primary" disabled={submitting}>
                {submitting ? "Ingesting…" : "Ingest & Embed"}
              </button>
            </div>
          </form>
        </section>
      )}

      <section className="surface">
        {loading ? (
          <div className="empty-state">Loading authorized documents…</div>
        ) : docs.length === 0 ? (
          <div className="empty-state">
            <FileText size={26} />
            <p>No documents are visible to your current role and clearance.</p>
          </div>
        ) : (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Document</th>
                  <th>Classification</th>
                  <th>Allowed Roles</th>
                  <th>Allowed Depts</th>
                  <th>Chunks</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {docs.map((doc) => (
                  <tr key={doc.id}>
                    <td>
                      <div style={{ fontWeight: 600 }}>{doc.title}</div>
                      <div className="mono" style={{ fontSize: 11.5, color: "var(--text-muted)" }}>
                        {doc.source_filename}
                      </div>
                    </td>
                    <td>
                      <span className={`badge badge-level-${doc.classification_level}`}>
                        L{doc.classification_level} {doc.classification_label}
                      </span>
                    </td>
                    <td>
                      {doc.allowed_roles.length ? (
                        <div style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
                          {doc.allowed_roles.map((r) => (
                            <span key={r} className="badge badge-neutral">
                              {r}
                            </span>
                          ))}
                        </div>
                      ) : (
                        <span style={{ color: "var(--text-muted)", fontSize: 12 }}>Any role</span>
                      )}
                    </td>
                    <td>
                      {doc.allowed_departments.length ? (
                        <div style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
                          {doc.allowed_departments.map((d) => (
                            <span key={d} className="badge badge-neutral">
                              {d}
                            </span>
                          ))}
                        </div>
                      ) : (
                        <span style={{ color: "var(--text-muted)", fontSize: 12 }}>Any dept</span>
                      )}
                    </td>
                    <td className="mono">{doc.chunk_count}</td>
                    <td>
                      {doc.can_manage ? (
                        <div style={{ display: "flex", gap: 6 }}>
                          <button
                            type="button"
                            className="btn btn-sm"
                            onClick={() => openEditModal(doc)}
                          >
                            <Edit3 size={13} />
                            <span>ACL</span>
                          </button>
                          <button
                            type="button"
                            className="btn btn-sm btn-danger"
                            onClick={() => void handleDelete(doc)}
                            aria-label={`Delete ${doc.title}`}
                          >
                            <Trash2 size={13} />
                          </button>
                        </div>
                      ) : (
                        <span style={{ fontSize: 12, color: "var(--text-muted)" }}>Read-only</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {editingDoc && (
        <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label="Edit Document ACL">
          <div className="modal-card">
            <h2 className="surface-title" style={{ marginBottom: 4 }}>
              Update Access Control
            </h2>
            <p style={{ margin: "0 0 16px", fontSize: 13, color: "var(--text-secondary)" }}>
              {editingDoc.title} — changes sync atomically to all {editingDoc.chunk_count} chunk(s).
            </p>

            <form onSubmit={handleSaveAcl} style={{ display: "flex", flexDirection: "column", gap: 14 }}>
              <div className="field">
                <label htmlFor="edit-class-level">Classification Level</label>
                <select
                  id="edit-class-level"
                  className="select-input"
                  value={editLevel}
                  onChange={(e) => setEditLevel(Number(e.target.value))}
                >
                  {CLASSIFICATION_OPTIONS.map((opt) => (
                    <option key={opt.level} value={opt.level}>
                      {opt.title}
                    </option>
                  ))}
                </select>
              </div>

              <div className="field">
                <label>Allowed Roles (empty = any role)</label>
                <div className="chip-toggle-group">
                  {ROLE_OPTIONS.map((role) => (
                    <button
                      key={role}
                      type="button"
                      className={`chip-toggle${editRoles.includes(role) ? " selected" : ""}`}
                      onClick={() => setEditRoles((prev) => toggleItem(prev, role))}
                    >
                      {role}
                    </button>
                  ))}
                </div>
              </div>

              <div className="field">
                <label>Allowed Departments (empty = any dept)</label>
                <div className="chip-toggle-group">
                  {DEPT_OPTIONS.map((dept) => (
                    <button
                      key={dept}
                      type="button"
                      className={`chip-toggle${editDepts.includes(dept) ? " selected" : ""}`}
                      onClick={() => setEditDepts((prev) => toggleItem(prev, dept))}
                    >
                      {dept}
                    </button>
                  ))}
                </div>
              </div>

              <div className="modal-actions">
                <button type="button" className="btn" onClick={() => setEditingDoc(null)}>
                  Cancel
                </button>
                <button type="submit" className="btn btn-primary">
                  Save ACL
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
