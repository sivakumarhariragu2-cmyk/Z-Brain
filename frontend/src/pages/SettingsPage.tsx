import React, { useEffect, useState } from "react";
import { Trash2, UserPlus, Plus, History } from "lucide-react";
import {
  api,
  type AuditLogEntry,
  type MemberRole,
  type OrgInvitation,
  type OrgMember,
} from "../lib/api";
import { useOrg } from "../contexts/OrgContext";

const ROLES: MemberRole[] = ["owner", "admin", "editor", "reviewer", "viewer"];

export function SettingsPage() {
  const { activeOrg, refreshOrgs, registerOrg } = useOrg();
  const [members, setMembers] = useState<OrgMember[]>([]);
  const [invitations, setInvitations] = useState<OrgInvitation[]>([]);
  const [auditLogs, setAuditLogs] = useState<AuditLogEntry[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Create new org state
  const [newOrgName, setNewOrgName] = useState("");
  const [newOrgSlug, setNewOrgSlug] = useState("");

  // Invite member state
  const [inviteEmail, setInviteEmail] = useState("");
  const [inviteRole, setInviteRole] = useState<MemberRole>("viewer");

  const canAdmin = activeOrg?.role === "owner" || activeOrg?.role === "admin";

  const loadOrgData = async () => {
    if (!activeOrg) return;
    setError(null);
    try {
      const [m, logs] = await Promise.all([
        api.listMembers(activeOrg.id),
        api.listAuditLogs(activeOrg.id, 30),
      ]);
      setMembers(m);
      setAuditLogs(logs);
      if (canAdmin) {
        const invs = await api.listInvitations(activeOrg.id);
        setInvitations(invs);
      } else {
        setInvitations([]);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load organization details.");
    }
  };

  useEffect(() => {
    loadOrgData();
  }, [activeOrg?.id, activeOrg?.role]);

  const handleCreateOrg = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setNotice(null);
    try {
      const created = await api.createOrg({ name: newOrgName, slug: newOrgSlug });
      registerOrg(created);
      await refreshOrgs();
      setNewOrgName("");
      setNewOrgSlug("");
      setNotice(`Created organization '${created.name}'.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create organization.");
    }
  };

  const handleInvite = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeOrg) return;
    setError(null);
    setNotice(null);
    try {
      const inv = await api.createInvitation(activeOrg.id, {
        email: inviteEmail,
        role: inviteRole,
      });
      setInviteEmail("");
      setNotice(
        inv.invite_url
          ? `Invitation created for ${inv.email}. Share link: ${inv.invite_url}`
          : `Invitation sent to ${inv.email}.`
      );
      await loadOrgData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to send invitation.");
    }
  };

  const handleRoleChange = async (memberId: string, role: MemberRole) => {
    if (!activeOrg) return;
    setError(null);
    try {
      await api.updateMemberRole(activeOrg.id, memberId, role);
      await loadOrgData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update role.");
    }
  };

  const handleRemoveMember = async (memberId: string) => {
    if (!activeOrg) return;
    setError(null);
    try {
      await api.removeMember(activeOrg.id, memberId);
      await loadOrgData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to remove member.");
    }
  };

  const handleRevokeInvite = async (invId: string) => {
    if (!activeOrg) return;
    setError(null);
    try {
      await api.revokeInvitation(activeOrg.id, invId);
      await loadOrgData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to revoke invitation.");
    }
  };

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold text-slate-900 dark:text-white">
          Organization &amp; Access Settings
        </h1>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Manage organizations, member invitations, role-based access control, and audit logs.
        </p>
      </div>

      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700 dark:border-red-900/50 dark:bg-red-950/40 dark:text-red-300">
          {error}
        </div>
      )}
      {notice && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800 break-all dark:border-emerald-900/50 dark:bg-emerald-950/40 dark:text-emerald-200">
          {notice}
        </div>
      )}

      {/* Create Organization */}
      <section className="rounded-xl border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
        <h2 className="text-base font-semibold text-slate-900 dark:text-white">
          Create New Organization
        </h2>
        <form onSubmit={handleCreateOrg} className="mt-4 grid gap-3 sm:grid-cols-3">
          <input
            required
            value={newOrgName}
            onChange={(e) => setNewOrgName(e.target.value)}
            placeholder="Organization name"
            className="rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-800"
          />
          <input
            required
            value={newOrgSlug}
            onChange={(e) => setNewOrgSlug(e.target.value)}
            pattern="^[a-z0-9]+(?:-[a-z0-9]+)*$"
            placeholder="slug-name"
            className="rounded-lg border border-slate-300 px-3 py-2 text-sm font-mono dark:border-slate-700 dark:bg-slate-800"
          />
          <button
            type="submit"
            className="inline-flex items-center justify-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700"
          >
            <Plus className="h-4 w-4" /> Create
          </button>
        </form>
      </section>

      {activeOrg && (
        <>
          {/* Members & Invitations */}
          <section className="rounded-xl border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900 space-y-5">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-semibold text-slate-900 dark:text-white">
                Members — {activeOrg.name}
              </h2>
              <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-xs font-medium text-indigo-700 dark:bg-indigo-950 dark:text-indigo-300">
                Your role: {activeOrg.role}
              </span>
            </div>

            {canAdmin && (
              <form onSubmit={handleInvite} className="grid gap-3 sm:grid-cols-4">
                <input
                  type="email"
                  required
                  value={inviteEmail}
                  onChange={(e) => setInviteEmail(e.target.value)}
                  placeholder="colleague@company.com"
                  className="sm:col-span-2 rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-800"
                />
                <select
                  value={inviteRole}
                  onChange={(e) => setInviteRole(e.target.value as MemberRole)}
                  className="rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-800"
                >
                  {ROLES.map((r) => (
                    <option key={r} value={r}>
                      {r}
                    </option>
                  ))}
                </select>
                <button
                  type="submit"
                  className="inline-flex items-center justify-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700"
                >
                  <UserPlus className="h-4 w-4" /> Invite
                </button>
              </form>
            )}

            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead className="border-b border-slate-200 text-xs uppercase text-slate-500 dark:border-slate-800">
                  <tr>
                    <th className="py-2 pr-4">User</th>
                    <th className="py-2 pr-4">Role</th>
                    {canAdmin && <th className="py-2 text-right">Actions</th>}
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
                  {members.map((m) => (
                    <tr key={m.id}>
                      <td className="py-2.5 pr-4">
                        <p className="font-medium text-slate-900 dark:text-white">
                          {m.full_name || m.email}
                        </p>
                        <p className="text-xs text-slate-500">{m.email}</p>
                      </td>
                      <td className="py-2.5 pr-4">
                        {canAdmin ? (
                          <select
                            value={m.role}
                            onChange={(e) => handleRoleChange(m.id, e.target.value as MemberRole)}
                            className="rounded border border-slate-200 bg-slate-50 px-2 py-1 text-xs dark:border-slate-700 dark:bg-slate-800"
                          >
                            {ROLES.map((r) => (
                              <option key={r} value={r}>
                                {r}
                              </option>
                            ))}
                          </select>
                        ) : (
                          <span className="rounded bg-slate-100 px-2 py-0.5 text-xs dark:bg-slate-800">
                            {m.role}
                          </span>
                        )}
                      </td>
                      {canAdmin && (
                        <td className="py-2.5 text-right">
                          <button
                            onClick={() => handleRemoveMember(m.id)}
                            className="rounded p-1 text-slate-400 hover:bg-red-50 hover:text-red-600 dark:hover:bg-red-950/40"
                            title="Remove member"
                          >
                            <Trash2 className="h-4 w-4" />
                          </button>
                        </td>
                      )}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {canAdmin && invitations.length > 0 && (
              <div className="pt-2">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-2">
                  Invitations
                </h3>
                <div className="space-y-2">
                  {invitations.map((inv) => (
                    <div
                      key={inv.id}
                      className="flex items-center justify-between rounded-lg border border-slate-200 px-3 py-2 text-xs dark:border-slate-800"
                    >
                      <div>
                        <span className="font-medium text-slate-800 dark:text-slate-200">
                          {inv.email}
                        </span>{" "}
                        · {inv.role} ·{" "}
                        <span className="uppercase text-slate-500">{inv.status}</span>
                      </div>
                      {inv.status === "pending" && (
                        <button
                          onClick={() => handleRevokeInvite(inv.id)}
                          className="text-red-600 hover:underline"
                        >
                          Revoke
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            )}
          </section>

          {/* Audit Logs */}
          <section className="rounded-xl border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
            <div className="flex items-center gap-2 mb-4">
              <History className="h-4 w-4 text-slate-500" />
              <h2 className="text-base font-semibold text-slate-900 dark:text-white">
                Append-Only Audit Log
              </h2>
            </div>
            {auditLogs.length === 0 ? (
              <p className="text-sm text-slate-500">No audit events recorded yet.</p>
            ) : (
              <div className="space-y-2 max-h-64 overflow-y-auto">
                {auditLogs.map((log) => (
                  <div
                    key={log.id}
                    className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2 text-xs dark:bg-slate-800/60"
                  >
                    <div>
                      <span className="font-mono font-medium text-indigo-600 dark:text-indigo-400">
                        {log.action}
                      </span>{" "}
                      <span className="text-slate-600 dark:text-slate-300">
                        by {log.actor_email || "system"}
                      </span>
                    </div>
                    <span className="text-slate-400">
                      {new Date(log.created_at).toLocaleString()}
                    </span>
                  </div>
                ))}
              </div>
            )}
          </section>
        </>
      )}
    </div>
  );
}
