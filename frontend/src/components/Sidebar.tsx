import {
  FileLock2,
  GitCompareArrows,
  MessageSquareText,
  ScrollText,
  ShieldCheck,
} from "lucide-react";
import type { HealthResponse } from "../types";

export type NavTab = "query" | "documents" | "audit" | "compare";

interface SidebarProps {
  activeTab: NavTab;
  onSelect: (tab: NavTab) => void;
  health: HealthResponse | null;
}

const NAV_ITEMS: { id: NavTab; label: string; icon: typeof ShieldCheck }[] = [
  { id: "query", label: "RAG Playground", icon: MessageSquareText },
  { id: "documents", label: "Documents & ACLs", icon: FileLock2 },
  { id: "audit", label: "Audit Log", icon: ScrollText },
  { id: "compare", label: "Isolation Compare", icon: GitCompareArrows },
];

export function Sidebar({ activeTab, onSelect, health }: SidebarProps) {
  return (
    <aside className="sidebar">
      <div className="brand">
        <div className="brand-mark" aria-hidden="true">
          <ShieldCheck size={19} />
        </div>
        <div>
          <div className="brand-title">VaultRAG</div>
          <div className="brand-sub">Multi-Tenant Security</div>
        </div>
      </div>

      <nav className="nav-list" aria-label="Main navigation">
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          const active = activeTab === item.id;
          return (
            <button
              key={item.id}
              id={`nav-${item.id}`}
              type="button"
              className={`nav-item${active ? " active" : ""}`}
              onClick={() => onSelect(item.id)}
              aria-current={active ? "page" : undefined}
            >
              <Icon size={17} />
              <span>{item.label}</span>
            </button>
          );
        })}
      </nav>

      <div className="sidebar-status" aria-label="Security runtime status">
        <div className="status-row">
          <span>
            <span className={`status-dot${health?.rls_bypass_disabled ? "" : " warn"}`} />
            Postgres RLS
          </span>
          <span className="mono">{health?.rls_bypass_disabled ? "ENFORCED" : "CHECK"}</span>
        </div>
        <div className="status-row">
          <span>DB Role</span>
          <span className="mono">{health?.rls_role || "—"}</span>
        </div>
        <div className="status-row">
          <span>Embeddings</span>
          <span className="mono">{health?.embedding_provider || "—"}</span>
        </div>
        <div className="status-row">
          <span>LLM</span>
          <span className="mono">{health?.llm_provider || "—"}</span>
        </div>
      </div>
    </aside>
  );
}
