import React, { useEffect, useState } from "react";
import {
  FlaskConical,
  Play,
  CheckCircle2,
  XCircle,
  Plus,
  Sparkles,
  ShieldAlert,
  FileText,
} from "lucide-react";
import {
  api,
  type ClaimSummary,
  type Decision,
  type SimulationAction,
  type SimulationDetail,
  type SimulationSummary,
} from "../lib/api";
import { useOrg } from "../contexts/OrgContext";

export function PolicySimulationLabPage() {
  const { activeOrg } = useOrg();
  const [sims, setSims] = useState<SimulationSummary[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<SimulationDetail | null>(null);

  const [claims, setClaims] = useState<ClaimSummary[]>([]);
  const [decisions, setDecisions] = useState<Decision[]>([]);

  const [showCreate, setShowCreate] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [targetClaimId, setTargetClaimId] = useState("");
  const [action, setAction] = useState<SimulationAction>("modify_claim");
  const [proposedValue, setProposedValue] = useState("");
  const [proposedUnit, setProposedUnit] = useState("");
  const [proposedStmt, setProposedStmt] = useState("");

  const [reason, setReason] = useState("");
  const [linkDecisionId, setLinkDecisionId] = useState("");
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const canEdit =
    activeOrg?.role === "owner" ||
    activeOrg?.role === "admin" ||
    activeOrg?.role === "editor";
  const canApprove = activeOrg?.role === "owner" || activeOrg?.role === "admin";

  const fetchSims = async () => {
    if (!activeOrg) return;
    try {
      const list = await api.listSimulations(activeOrg.id);
      setSims(list);
      if (list.length > 0 && !list.some((s) => s.id === selectedId)) {
        setSelectedId(list[0].id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load simulations.");
    }
  };

  useEffect(() => {
    if (!activeOrg) return;
    fetchSims();
    Promise.all([api.listClaims(activeOrg.id), api.listDecisions(activeOrg.id)])
      .then(([c, d]) => {
        setClaims(c);
        setDecisions(d);
        if (c.length > 0 && !targetClaimId) setTargetClaimId(c[0].id);
      })
      .catch(() => {});
  }, [activeOrg?.id]);

  useEffect(() => {
    if (!activeOrg || !selectedId) {
      setDetail(null);
      return;
    }
    api
      .getSimulation(activeOrg.id, selectedId)
      .then(setDetail)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load simulation."));
  }, [activeOrg?.id, selectedId]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeOrg) return;
    setError(null);
    setNotice(null);
    try {
      const created = await api.createSimulation(activeOrg.id, {
        name,
        description: description || undefined,
        changes: [
          {
            action,
            claim_id: targetClaimId || undefined,
            proposed_value: proposedValue || undefined,
            proposed_unit: proposedUnit || undefined,
            proposed_statement: proposedStmt || undefined,
          },
        ],
      });
      setName("");
      setDescription("");
      setProposedValue("");
      setProposedUnit("");
      setProposedStmt("");
      setShowCreate(false);
      setSelectedId(created.id);
      setDetail(created);
      setNotice("Simulation draft created. Run it to compute deterministic impacts.");
      await fetchSims();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create simulation.");
    }
  };

  const handleRun = async () => {
    if (!activeOrg || !detail) return;
    setRunning(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await api.runSimulation(activeOrg.id, detail.id);
      setDetail(updated);
      setNotice(
        `Simulation completed: ${updated.deterministic_impacts.length} deterministic impact(s) found. Live knowledge was NOT modified.`
      );
      await fetchSims();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Simulation run failed.");
    } finally {
      setRunning(false);
    }
  };

  const handleApprove = async () => {
    if (!activeOrg || !detail) return;
    setError(null);
    setNotice(null);
    try {
      const updated = await api.approveSimulation(activeOrg.id, detail.id, {
        reason: reason || undefined,
        link_decision_id: linkDecisionId || undefined,
      });
      setDetail(updated);
      setReason("");
      setNotice("Simulation approved and applied to live Claim Ledger + logged to audit trail.");
      await fetchSims();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Approval failed.");
    }
  };

  const handleReject = async () => {
    if (!activeOrg || !detail) return;
    setError(null);
    try {
      const updated = await api.rejectSimulation(activeOrg.id, detail.id, {
        reason: reason || undefined,
      });
      setDetail(updated);
      setReason("");
      setNotice("Simulation rejected; live knowledge unchanged.");
      await fetchSims();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Rejection failed.");
    }
  };

  if (!activeOrg) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-8 text-sm text-slate-500 dark:border-slate-800 dark:bg-slate-900">
        Create or select an organization to run policy simulations.
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900 dark:text-white">
            Policy Simulation Lab
          </h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Test proposed policy changes against Blast Radius, Decisions, and Contradictions before human approval.
          </p>
        </div>
        {canEdit && (
          <button
            onClick={() => setShowCreate((s) => !s)}
            className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700"
          >
            <Plus className="h-4 w-4" /> New Simulation
          </button>
        )}
      </div>

      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700 dark:border-red-900/50 dark:bg-red-950/40 dark:text-red-300">
          {error}
        </div>
      )}
      {notice && (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800 dark:border-emerald-900/50 dark:bg-emerald-950/40 dark:text-emerald-200">
          {notice}
        </div>
      )}

      {showCreate && canEdit && (
        <form
          onSubmit={handleCreate}
          className="rounded-xl border border-slate-200 bg-white p-5 space-y-3 dark:border-slate-800 dark:bg-slate-900"
        >
          <div className="grid gap-3 sm:grid-cols-2">
            <input
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Simulation name (e.g., Increase refund period 7d -> 14d)"
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-800"
            />
            <input
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Description (optional)"
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-800"
            />
          </div>
          <div className="grid gap-3 sm:grid-cols-4">
            <select
              value={action}
              onChange={(e) => setAction(e.target.value as SimulationAction)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-800"
            >
              <option value="modify_claim">modify_claim</option>
              <option value="retire_claim">retire_claim</option>
            </select>
            <select
              required
              value={targetClaimId}
              onChange={(e) => setTargetClaimId(e.target.value)}
              className="sm:col-span-2 rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-800"
            >
              {claims.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.claim_key}: {(c.statement || "").slice(0, 60)}
                </option>
              ))}
            </select>
            <div className="flex gap-2">
              <input
                value={proposedValue}
                onChange={(e) => setProposedValue(e.target.value)}
                placeholder="Value (14)"
                className="w-1/2 rounded-lg border border-slate-300 px-2.5 py-2 text-sm dark:border-slate-700 dark:bg-slate-800"
              />
              <input
                value={proposedUnit}
                onChange={(e) => setProposedUnit(e.target.value)}
                placeholder="Unit (days)"
                className="w-1/2 rounded-lg border border-slate-300 px-2.5 py-2 text-sm dark:border-slate-700 dark:bg-slate-800"
              />
            </div>
          </div>
          <input
            value={proposedStmt}
            onChange={(e) => setProposedStmt(e.target.value)}
            placeholder="Proposed new statement wording (optional)"
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-800"
          />
          <button
            type="submit"
            className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700"
          >
            Create Draft Simulation
          </button>
        </form>
      )}

      <div className="grid gap-6 lg:grid-cols-12">
        <div className="lg:col-span-4 rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900 overflow-hidden">
          {sims.length === 0 ? (
            <div className="p-8 text-center">
              <FlaskConical className="mx-auto h-8 w-8 text-slate-300 dark:text-slate-600" />
              <p className="mt-2 text-sm text-slate-500">No simulations created yet.</p>
            </div>
          ) : (
            <div className="divide-y divide-slate-100 dark:divide-slate-800">
              {sims.map((s) => (
                <button
                  key={s.id}
                  onClick={() => setSelectedId(s.id)}
                  className={`w-full text-left px-4 py-3 ${
                    selectedId === s.id
                      ? "bg-indigo-50/70 dark:bg-indigo-950/40"
                      : "hover:bg-slate-50 dark:hover:bg-slate-800/40"
                  }`}
                >
                  <div className="flex justify-between text-xs">
                    <span className="font-semibold text-slate-900 dark:text-white truncate">
                      {s.name}
                    </span>
                    <span className="rounded bg-slate-100 px-2 py-0.5 text-[10px] font-semibold uppercase dark:bg-slate-800">
                      {s.status}
                    </span>
                  </div>
                  <p className="mt-1 text-[11px] text-slate-500">
                    {s.change_count} change(s) · {s.impact_count} impact(s)
                  </p>
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="lg:col-span-8 rounded-xl border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
          {!detail ? (
            <div className="py-12 text-center text-sm text-slate-500">
              Select a simulation to inspect current vs proposed changes and impact analysis.
            </div>
          ) : (
            <div className="space-y-6">
              <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 pb-4 dark:border-slate-800">
                <div>
                  <h2 className="text-lg font-semibold">{detail.name}</h2>
                  {detail.description && (
                    <p className="text-xs text-slate-500 mt-0.5">{detail.description}</p>
                  )}
                </div>
                {canEdit && detail.status !== "archived" && (
                  <button
                    onClick={handleRun}
                    disabled={running}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
                  >
                    <Play className="h-3.5 w-3.5" />
                    {running ? "Running…" : "Run Impact Analysis"}
                  </button>
                )}
              </div>

              {/* Current vs Proposed */}
              <div className="space-y-2">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                  Proposed Changes
                </h3>
                {detail.changes.map((c) => (
                  <div
                    key={c.id}
                    className="grid gap-3 sm:grid-cols-2 rounded-lg border border-slate-200 p-3 text-xs dark:border-slate-800"
                  >
                    <div>
                      <span className="font-semibold text-slate-500 block">
                        Current ({c.claim_key || c.action})
                      </span>
                      <p className="mt-1 text-slate-700 dark:text-slate-300">
                        {c.current_statement || "—"}
                      </p>
                      <p className="mt-0.5 font-mono text-slate-400">
                        {c.current_value || "—"} {c.current_unit || ""}
                      </p>
                    </div>
                    <div className="border-t sm:border-t-0 sm:border-l border-slate-200 pt-2 sm:pt-0 sm:pl-3 dark:border-slate-800">
                      <span className="font-semibold text-indigo-600 block">
                        Proposed ({c.action})
                      </span>
                      <p className="mt-1 text-slate-900 dark:text-white">
                        {c.payload.proposed_statement || "(Value/Status update)"}
                      </p>
                      <p className="mt-0.5 font-mono text-indigo-600">
                        {c.payload.proposed_value || "—"} {c.payload.proposed_unit || ""}
                      </p>
                    </div>
                  </div>
                ))}
              </div>

              {/* Deterministic Impacts */}
              <div className="space-y-2">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-700 dark:text-slate-300 flex items-center gap-1.5">
                  <ShieldAlert className="h-4 w-4 text-red-600" />
                  Deterministic Impacts ({detail.deterministic_impacts.length})
                </h3>
                {detail.deterministic_impacts.length === 0 ? (
                  <p className="text-xs text-slate-400">
                    Run the simulation to calculate deterministic impacts.
                  </p>
                ) : (
                  detail.deterministic_impacts.map((imp) => (
                    <div
                      key={imp.id}
                      className="rounded-lg border border-slate-200 p-3 text-xs dark:border-slate-800"
                    >
                      <div className="flex justify-between font-semibold">
                        <span>{imp.affected_claim_key || imp.affected_decision_title || "Impact"}</span>
                        <span className="uppercase text-red-600">{imp.impact_severity}</span>
                      </div>
                      <p className="mt-1 text-slate-600 dark:text-slate-300">{imp.explanation}</p>
                    </div>
                  ))
                )}
              </div>

              {detail.impacted_documents.length > 0 && (
                <div className="text-xs text-slate-500 flex items-center gap-1.5">
                  <FileText className="h-3.5 w-3.5" />
                  Impacted Documents: {detail.impacted_documents.join(", ")}
                </div>
              )}

              {/* AI-Assisted Suggestions (Strictly Separated) */}
              {detail.ai_suggestions.length > 0 && (
                <div className="rounded-xl border border-indigo-200 bg-indigo-50/40 p-4 space-y-2 dark:border-indigo-900 dark:bg-indigo-950/20">
                  <h3 className="text-xs font-semibold uppercase tracking-wider text-indigo-700 dark:text-indigo-300 flex items-center gap-1.5">
                    <Sparkles className="h-4 w-4" /> AI-Assisted Risk Suggestions (Non-Deterministic)
                  </h3>
                  {detail.ai_suggestions.map((s) => (
                    <p key={s.id} className="text-xs text-slate-700 dark:text-slate-300">
                      • {s.explanation.replace("[AI SUGGESTION]", "").trim()}
                    </p>
                  ))}
                </div>
              )}

              {/* Approval Gate */}
              {canApprove && detail.status === "completed" && (
                <div className="rounded-xl border border-slate-200 p-4 space-y-3 dark:border-slate-800">
                  <p className="text-xs font-semibold text-slate-700 dark:text-slate-200">
                    Human Approval Gate (Owner / Admin)
                  </p>
                  <div className="grid gap-2 sm:grid-cols-2 text-xs">
                    <input
                      value={reason}
                      onChange={(e) => setReason(e.target.value)}
                      placeholder="Approval or rejection rationale…"
                      className="rounded border border-slate-300 px-2.5 py-1.5 dark:border-slate-700 dark:bg-slate-800"
                    />
                    <select
                      value={linkDecisionId}
                      onChange={(e) => setLinkDecisionId(e.target.value)}
                      className="rounded border border-slate-300 px-2.5 py-1.5 dark:border-slate-700 dark:bg-slate-800"
                    >
                      <option value="">Optional: Link to Decision…</option>
                      {decisions.map((d) => (
                        <option key={d.id} value={d.id}>
                          {d.title}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="flex gap-2">
                    <button
                      onClick={handleApprove}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-600 px-3.5 py-2 text-xs font-medium text-white hover:bg-emerald-700"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" /> Approve &amp; Apply Changes
                    </button>
                    <button
                      onClick={handleReject}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-red-200 px-3.5 py-2 text-xs font-medium text-red-700 hover:bg-red-50 dark:border-red-900 dark:text-red-300"
                    >
                      <XCircle className="h-3.5 w-3.5" /> Reject
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
