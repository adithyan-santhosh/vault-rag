import { type FormEvent, useCallback, useEffect, useState } from "react";
import { ShieldCheck } from "lucide-react";
import { api } from "./api/client";
import { AuditView } from "./components/AuditView";
import { CompareView } from "./components/CompareView";
import { DocumentsView } from "./components/DocumentsView";
import { PersonaBar } from "./components/PersonaBar";
import { QueryView } from "./components/QueryView";
import { type NavTab, Sidebar } from "./components/Sidebar";
import type { HealthResponse, UserProfile } from "./types";

const TOKEN_STORAGE_KEY = "vaultrag_token";
const USER_STORAGE_KEY = "vaultrag_user";

export default function App() {
  const [activeTab, setActiveTab] = useState<NavTab>("query");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [personas, setPersonas] = useState<UserProfile[]>([]);
  const [demoMode, setDemoMode] = useState(true);
  const [token, setToken] = useState<string | null>(() => localStorage.getItem(TOKEN_STORAGE_KEY));
  const [user, setUser] = useState<UserProfile | null>(() => {
    const raw = localStorage.getItem(USER_STORAGE_KEY);
    if (!raw) return null;
    try {
      return JSON.parse(raw) as UserProfile;
    } catch {
      return null;
    }
  });
  const [booting, setBooting] = useState(true);
  const [switching, setSwitching] = useState(false);
  const [authError, setAuthError] = useState<string | null>(null);

  // Manual login state when DEMO_MODE=false
  const [loginEmail, setLoginEmail] = useState("");
  const [loginPassword, setLoginPassword] = useState("");

  const persistSession = useCallback((nextToken: string, nextUser: UserProfile) => {
    setToken(nextToken);
    setUser(nextUser);
    localStorage.setItem(TOKEN_STORAGE_KEY, nextToken);
    localStorage.setItem(USER_STORAGE_KEY, JSON.stringify(nextUser));
  }, []);

  const switchPersona = useCallback(
    async (email: string) => {
      setSwitching(true);
      setAuthError(null);
      try {
        const res = await api.demoLogin(email);
        persistSession(res.access_token, res.user);
      } catch (err) {
        setAuthError(err instanceof Error ? err.message : "Failed to switch persona");
      } finally {
        setSwitching(false);
      }
    },
    [persistSession]
  );

  useEffect(() => {
    let cancelled = false;
    async function bootstrap() {
      try {
        const [healthRes, personaRes] = await Promise.all([
          api.health(),
          api.demoPersonas(),
        ]);
        if (cancelled) return;
        setHealth(healthRes);
        setDemoMode(personaRes.demo_mode);
        setPersonas(personaRes.personas);

        if (!token && personaRes.demo_mode && personaRes.personas.length > 0) {
          // Default to Bob (Engineer) so the very first query demonstrates RBAC filtering!
          const preferred =
            personaRes.personas.find((p) => p.email === "bob@acme.demo") ||
            personaRes.personas[0];
          const res = await api.demoLogin(preferred.email);
          if (!cancelled) {
            persistSession(res.access_token, res.user);
          }
        }
      } catch (err) {
        if (!cancelled) {
          setAuthError(
            err instanceof Error ? err.message : "Could not connect to VaultRAG backend"
          );
        }
      } finally {
        if (!cancelled) setBooting(false);
      }
    }
    void bootstrap();
    return () => {
      cancelled = true;
    };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  async function handlePasswordLogin(e: FormEvent) {
    e.preventDefault();
    setAuthError(null);
    try {
      const res = await api.login(loginEmail, loginPassword);
      persistSession(res.access_token, res.user);
    } catch (err) {
      setAuthError(err instanceof Error ? err.message : "Login failed");
    }
  }

  if (booting) {
    return (
      <div style={{ minHeight: "100vh", display: "grid", placeItems: "center" }}>
        <div className="surface" style={{ textAlign: "center", padding: "32px 44px" }}>
          <ShieldCheck size={28} color="var(--accent)" />
          <p style={{ margin: "10px 0 0", fontWeight: 600 }}>Connecting to VaultRAG…</p>
        </div>
      </div>
    );
  }

  if (!token || !user) {
    return (
      <div style={{ minHeight: "100vh", display: "grid", placeItems: "center", padding: 20 }}>
        <div className="surface" style={{ width: "100%", maxWidth: 420 }}>
          <div className="brand" style={{ border: "none", padding: 0, marginBottom: 16 }}>
            <div className="brand-mark">
              <ShieldCheck size={19} />
            </div>
            <div>
              <div className="brand-title">VaultRAG</div>
              <div className="brand-sub">Sign in to access your tenant workspace</div>
            </div>
          </div>
          {authError && (
            <div className="alert alert-error" style={{ marginBottom: 14 }}>
              <span>{authError}</span>
            </div>
          )}
          <form onSubmit={handlePasswordLogin} style={{ display: "flex", flexDirection: "column", gap: 12 }}>
            <div className="field">
              <label htmlFor="login-email">Email</label>
              <input
                id="login-email"
                type="email"
                required
                className="text-input"
                value={loginEmail}
                onChange={(e) => setLoginEmail(e.target.value)}
              />
            </div>
            <div className="field">
              <label htmlFor="login-password">Password</label>
              <input
                id="login-password"
                type="password"
                required
                className="text-input"
                value={loginPassword}
                onChange={(e) => setLoginPassword(e.target.value)}
              />
            </div>
            <button type="submit" className="btn btn-primary" style={{ marginTop: 4 }}>
              Sign In
            </button>
          </form>
        </div>
      </div>
    );
  }

  return (
    <div className="app-shell">
      <Sidebar activeTab={activeTab} onSelect={setActiveTab} health={health} />
      <div className="main-col">
        <PersonaBar
          currentUser={user}
          personas={demoMode ? personas : []}
          switching={switching}
          onSwitch={(email) => void switchPersona(email)}
        />
        <main className="content">
          {authError && (
            <div className="alert alert-error" style={{ marginBottom: 16 }}>
              <span>{authError}</span>
            </div>
          )}
          {activeTab === "query" && <QueryView key={user.email} token={token} user={user} />}
          {activeTab === "documents" && (
            <DocumentsView key={user.email} token={token} user={user} />
          )}
          {activeTab === "audit" && <AuditView key={user.email} token={token} user={user} />}
          {activeTab === "compare" && <CompareView personas={personas} />}
        </main>
      </div>
    </div>
  );
}
