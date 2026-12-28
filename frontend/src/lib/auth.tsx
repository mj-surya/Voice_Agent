import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { api, post, refreshSession, session } from "./api";
import type { User, Workspace } from "./types";

type AuthState = {
  user: User | null;
  workspaces: Workspace[];
  workspace: Workspace | null;
  ready: boolean;
  login: (email: string, password: string) => Promise<User>;
  register: (data: { full_name: string; email: string; password: string; business_name: string }) => Promise<boolean>;
  logout: () => Promise<void>;
  switchWorkspace: (id: string) => void;
  reload: () => Promise<void>;
  can: (perm: string) => boolean;
};

const Ctx = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const [user, setUser] = useState<User | null>(null);
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [wsId, setWsId] = useState<string | null>(session.getWorkspace());
  const [ready, setReady] = useState(false);

  const loadContext = useCallback(async () => {
    // Fetch everything first, then commit state together, so guards never see a user without workspaces.
    const [me, list] = await Promise.all([
      api<User>("/auth/me", { workspace: false }),
      api<Workspace[]>("/workspaces", { workspace: false }),
    ]);
    const chosen = list.find((w) => w.id === session.getWorkspace())?.id ?? list[0]?.id ?? null;
    session.setWorkspace(chosen);
    setWorkspaces(list);
    setWsId(chosen);
    setUser(me);
    return me;
  }, []);

  const clear = useCallback(() => {
    session.setToken(null);
    setUser(null);
    setWorkspaces([]);
    qc.clear();
  }, [qc]);

  useEffect(() => {
    session.onLost(clear);
    (async () => {
      try {
        if (await refreshSession()) await loadContext();
      } catch {
        clear();
      } finally {
        setReady(true);
      }
    })();
  }, [clear, loadContext]);

  const value = useMemo<AuthState>(() => {
    const workspace = workspaces.find((w) => w.id === wsId) ?? null;
    return {
      user, workspaces, workspace, ready,
      login: async (email, password) => {
        const r = await post("/auth/login", { email, password }, false);
        session.setToken(r.access_token);
        return loadContext();
      },
      register: async (data) => {
        const r = await post<{ access_token: string; workspace_id: string; verification_email_sent?: boolean }>("/auth/register", data, false);
        session.setToken(r.access_token);
        session.setWorkspace(r.workspace_id);
        await loadContext();
        return r.verification_email_sent !== false;
      },
      logout: async () => {
        try { await post("/auth/logout", undefined, false); } finally { clear(); }
      },
      switchWorkspace: (id) => {
        session.setWorkspace(id);
        setWsId(id);
        qc.clear();
      },
      reload: async () => { await loadContext(); },
      can: (perm) => !!workspace?.permissions?.includes(perm),
    };
  }, [user, workspaces, wsId, ready, loadContext, clear, qc]);

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAuth() {
  const v = useContext(Ctx);
  if (!v) throw new Error("useAuth outside AuthProvider");
  return v;
}
