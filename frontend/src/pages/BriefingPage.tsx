import React, { useState } from "react";
import { Link } from "react-router-dom";
import { Building2, Shield, ArrowRight, Plus } from "lucide-react";
import { useOrg } from "../contexts/OrgContext";
import { api } from "../lib/api";
import { NAV_ITEMS } from "../lib/navigation";

export function BriefingPage() {
  const { orgs, activeOrg, loading, error: orgError, registerOrg, refreshOrgs } = useOrg();
  const [name, setName] = useState("");
  const [slug, setSlug] = useState("");
  const [description, setDescription] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);

  const handleCreateOrg = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setCreating(true);
    try {
      const org = await api.createOrg({ name, slug, description: description || undefined });
      registerOrg(org);
      await refreshOrgs();
      setName("");
      setSlug("");
      setDescription("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create organization");
    } finally {
      setCreating(false);
    }
  };

  if (loading) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-8 text-sm text-slate-500 dark:border-slate-800 dark:bg-slate-900">
        Loading workspace…
      </div>
    );
  }

  if (orgs.length === 0) {
    return (
      <div className="mx-auto max-w-xl py-8">
        <div className="rounded-2xl border border-slate-200 bg-white p-8 shadow-sm dark:border-slate-800 dark:bg-slate-900">
          <div className="flex items-center gap-3 mb-4">
            <div className="rounded-lg bg-indigo-50 p-2.5 text-indigo-600 dark:bg-indigo-950 dark:text-indigo-400">
              <Building2 className="h-5 w-5" />
            </div>
            <div>
              <h1 className="text-lg font-semibold text-slate-900 dark:text-white">
                Create your first organization
              </h1>
              <p className="text-sm text-slate-500 dark:text-slate-400">
                All documents, claims, and knowledge graphs are isolated per organization.
              </p>
            </div>
          </div>

          {(error || orgError) && (
            <div className="mb-4 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700 dark:border-red-900/50 dark:bg-red-950/40 dark:text-red-300">
              {error || orgError}
            </div>
          )}

          <form onSubmit={handleCreateOrg} className="space-y-4">
            <div>
              <label className="block text-sm font-medium mb-1">Organization Name</label>
              <input
                required
                value={name}
                onChange={(e) => {
                  const v = e.target.value;
                  setName(v);
                  if (!slug || slug === name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "")) {
                    setSlug(v.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, ""));
                  }
                }}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-800"
                placeholder="Northstar Logistics"
              />
            </div>

            <div>
              <label className="block text-sm font-medium mb-1">URL Slug</label>
              <input
                required
                value={slug}
                onChange={(e) => setSlug(e.target.value)}
                pattern="^[a-z0-9]+(?:-[a-z0-9]+)*$"
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-mono dark:border-slate-700 dark:bg-slate-800"
                placeholder="northstar-logistics"
              />
            </div>

            <div>
              <label className="block text-sm font-medium mb-1">Description (optional)</label>
              <textarea
                rows={2}
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-800"
                placeholder="Company policies, SOPs, and operational decisions"
              />
            </div>

            <button
              type="submit"
              disabled={creating}
              className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2.5 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
            >
              <Plus className="h-4 w-4" />
              {creating ? "Creating…" : "Create Organization"}
            </button>
          </form>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900 dark:text-white">
            The Briefing
          </h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Active workspace: <span className="font-medium text-slate-700 dark:text-slate-200">{activeOrg?.name}</span>
          </p>
        </div>
        <Link
          to="/settings"
          className="inline-flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200 dark:hover:bg-slate-800"
        >
          <Shield className="h-4 w-4 text-indigo-600" />
          Manage Org &amp; Members ({activeOrg?.role})
        </Link>
      </div>

      <div className="rounded-xl border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
        <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400">
          Phase 1 Foundation Active — 13 Capabilities Roadmap
        </h2>
        <p className="mt-1 text-sm text-slate-600 dark:text-slate-300">
          Authentication, organization isolation (PostgreSQL RLS), RBAC, and audit logging are live. Upcoming phases will populate live metrics below.
        </p>

        <div className="mt-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {NAV_ITEMS.filter((n) => n.id !== "briefing").map((item) => (
            <Link
              key={item.id}
              to={item.path}
              className="group flex flex-col justify-between rounded-xl border border-slate-200 p-4 transition hover:border-indigo-300 hover:bg-slate-50/70 dark:border-slate-800 dark:hover:border-indigo-800 dark:hover:bg-slate-800/40"
            >
              <div>
                <div className="flex items-center justify-between">
                  <span className="text-sm font-semibold text-slate-900 dark:text-white">
                    {item.label}
                  </span>
                  <span className="rounded bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600 dark:bg-slate-800 dark:text-slate-300">
                    Phase {item.phase}
                  </span>
                </div>
                <p className="mt-1.5 text-xs text-slate-500 dark:text-slate-400">
                  {item.capabilitySummary}
                </p>
              </div>
              <div className="mt-3 flex items-center text-xs font-medium text-indigo-600 dark:text-indigo-400">
                Open <ArrowRight className="ml-1 h-3.5 w-3.5 transition-transform group-hover:translate-x-0.5" />
              </div>
            </Link>
          ))}
        </div>
      </div>
    </div>
  );
}
