import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, type Organization } from "../lib/api";
import { useAuth } from "./AuthContext";

interface OrgContextValue {
  orgs: Organization[];
  activeOrg: Organization | null;
  loading: boolean;
  error: string | null;
  selectOrg: (orgId: string) => void;
  registerOrg: (org: Organization) => void;
  refreshOrgs: () => Promise<void>;
}

const OrgContext = createContext<OrgContextValue | undefined>(undefined);
const STORAGE_KEY = "zbrain-active-org-id";

export function OrgProvider({ children }: { children: React.ReactNode }) {
  const { session } = useAuth();
  const [orgs, setOrgs] = useState<Organization[]>([]);
  const [activeOrgId, setActiveOrgId] = useState<string | null>(() =>
    localStorage.getItem(STORAGE_KEY)
  );
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const selectOrg = useCallback((orgId: string) => {
    setActiveOrgId(orgId);
    localStorage.setItem(STORAGE_KEY, orgId);
  }, []);

  const registerOrg = useCallback((org: Organization) => {
    setOrgs((prev) => [org, ...prev.filter((o) => o.id !== org.id)]);
    setActiveOrgId(org.id);
    localStorage.setItem(STORAGE_KEY, org.id);
    setError(null);
  }, []);

  const refreshOrgs = useCallback(async () => {
    if (!session) {
      setOrgs([]);
      setError(null);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const list = await api.listOrgs();
      setOrgs(list);
      const stored = localStorage.getItem(STORAGE_KEY);
      if (list.length > 0) {
        const valid = list.find((o) => o.id === stored) ?? list[0];
        setActiveOrgId(valid.id);
        localStorage.setItem(STORAGE_KEY, valid.id);
      } else {
        setActiveOrgId(null);
        localStorage.removeItem(STORAGE_KEY);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load organizations.");
    } finally {
      setLoading(false);
    }
  }, [session]);

  useEffect(() => {
    refreshOrgs();
  }, [refreshOrgs]);

  const activeOrg = orgs.find((o) => o.id === activeOrgId) ?? orgs[0] ?? null;

  return (
    <OrgContext.Provider
      value={{ orgs, activeOrg, loading, error, selectOrg, registerOrg, refreshOrgs }}
    >
      {children}
    </OrgContext.Provider>
  );
}

export function useOrg() {
  const ctx = useContext(OrgContext);
  if (!ctx) throw new Error("useOrg must be used inside OrgProvider");
  return ctx;
}
