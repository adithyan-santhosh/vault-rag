import { Shield } from "lucide-react";
import type { UserProfile } from "../types";

interface PersonaBarProps {
  currentUser: UserProfile;
  personas: UserProfile[];
  switching: boolean;
  onSwitch: (email: string) => void;
}

function initials(name: string): string {
  return name
    .split(" ")
    .filter(Boolean)
    .slice(0, 2)
    .map((p) => p[0]?.toUpperCase() || "")
    .join("");
}

export function PersonaBar({ currentUser, personas, switching, onSwitch }: PersonaBarProps) {
  const tenantClass =
    currentUser.tenant_id === "globex" ? "badge-tenant-globex" : "badge-tenant-acme";

  const acmePersonas = personas.filter((p) => p.tenant_id === "acme");
  const globexPersonas = personas.filter((p) => p.tenant_id === "globex");

  return (
    <header className="persona-bar">
      <div className="persona-active">
        <div className="persona-avatar" aria-hidden="true">
          {initials(currentUser.full_name)}
        </div>
        <div className="persona-meta">
          <div className="persona-name-row">
            <span>{currentUser.full_name}</span>
            <span className="mono" style={{ fontSize: 12, color: "var(--text-muted)" }}>
              {currentUser.email}
            </span>
          </div>
          <div className="persona-claims">
            <span className={`badge ${tenantClass}`}>
              tenant: {currentUser.tenant_id}
            </span>
            <span className="badge badge-neutral">
              dept: {currentUser.department}
            </span>
            <span className="badge badge-neutral">
              roles: {currentUser.roles.join(", ")}
            </span>
            <span className={`badge badge-level-${currentUser.clearance_level}`}>
              <Shield size={11} />
              L{currentUser.clearance_level} {currentUser.clearance_label}
            </span>
          </div>
        </div>
      </div>

      {personas.length > 0 && (
        <div className="persona-switcher">
          <label htmlFor="persona-select">Active Persona</label>
          <select
            id="persona-select"
            className="select-input"
            value={currentUser.email}
            disabled={switching}
            onChange={(e) => onSwitch(e.target.value)}
          >
            {acmePersonas.length > 0 && (
              <optgroup label="Acme Corp (acme)">
                {acmePersonas.map((p) => (
                  <option key={p.email} value={p.email}>
                    {p.full_name} — {p.roles.join("/")} · L{p.clearance_level}
                  </option>
                ))}
              </optgroup>
            )}
            {globexPersonas.length > 0 && (
              <optgroup label="Globex Inc (globex)">
                {globexPersonas.map((p) => (
                  <option key={p.email} value={p.email}>
                    {p.full_name} — {p.roles.join("/")} · L{p.clearance_level}
                  </option>
                ))}
              </optgroup>
            )}
          </select>
        </div>
      )}
    </header>
  );
}
