import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  History,
  RefreshCw,
  Search,
  TrendingDown,
  TrendingUp,
  UserCheck,
} from "lucide-react";
import {
  api,
  type DebtCategory,
  type DebtSnapshot,
  type DebtStatus,
  type KnowledgeDebtItem,
  type KnowledgeDebtSummary,
  type OrgMember,
} from "../lib/api";
import { useOrg } from "../contexts/OrgContext";

const CATEGORY_LABELS: Record<DebtCategory, string> = {
  stale_knowledge: "Stale Knowledge",
  unverified_knowledge: "Unverified Knowledge",
  contradictory_knowledge: "Contradictory Knowledge",
  low_confidence: "Low-Confidence",
  ownership_review: "Ownership & Review",
  documentation_gap: "Documentation Gap",
};

const SEV_STYLE: Record<string, string> = {
  critical: "bg-red-100 text-red-700 dark:bg-red-950/60 dark:text-red-300",
  high: "bg-orange-100 text-orange-700 dark:bg-orange-950/60 dark:text-orange-300",
  medium: "bg-amber-100 text-amber-700 dark:bg-amber-950/60 dark:text-amber-300",
  low: "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300",
};

export function KnowledgeDebtPage() {
  const { activeOrg } = useOrg();
  const [summary, setSummary] = useState<KnowledgeDebtSummary | null>(null);
  const [items, setItems] = useState<KnowledgeDebtItem[]>([]);
  const [totalItems, setTotalItems] = useState(0);
  const [trends, setTrends] = useState<DebtSnapshot[]>([]);
  const [members, setMembers] = useState<OrgMember[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const [categoryFilter, setCategoryFilter] = useState("");
  const [severityFilter, setSeverityFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [search, setSearch] = useState("");

  const [assigneeId, setAssigneeId] = useState("");
  const [notes, setNotes] = useState("");
  const [loading, setLoading] = useState(false);
  const [recalculating, setRecalculating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const canEdit =
    activeOrg?.role === "owner" || activeOrg?.role === "admin" || activeOrg?.role === "editor";

  const loadAll = async () => {
    if (!activeOrg) return;
    setLoading(true);
    setError(null);
    try {
      const [sum, listRes, snaps] = await Promise.all([
        api.getDebtSummary(activeOrg.id),
        api.listDebtItems(activeOrg.id, {
          category: categoryFilter || undefined,
          severity: severityFilter || undefined,
          status: statusFilter || undefined,
          search: search || undefined,
          limit: 100,
        }),
        api.getDebtTrends(activeOrg.id, 15),
      ]);
      setSummary(sum);
      setItems(listRes.items);
      setTotalItems(listRes.total);
      setTrends(snaps);
      if (listRes.items.length > 0 && !listRes.items.some((i) => i.id === selectedId)) {
        setSelectedId(listRes.items[0].id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Knowledge Debt.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!activeOrg) return;
    loadAll();
    api
      .listMembers(activeOrg.id)
      .then(setMembers)
      .catch(() => {});
  }, [activeOrg?.id, categoryFilter, severityFilter, statusFilter]);

  const handleRecalculate = async () => {
    if (!activeOrg) return;
    setRecalculating(true);
    setError(null);
    setNotice(null);
    try {
      await api.recalculateDebt(activeOrg.id, true, "Manual debt recalculation");
      setNotice("Knowledge Debt recalculated and snapshot recorded.");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Recalculation failed.");
    } finally {
      setRecalculating(false);
    }
  };

  const selected = items.find((i) => i.id === selectedId) ?? null;

  const handleAssign = async () => {
    if (!activeOrg || !selected || !assigneeId) return;
    setError(null);
    setNotice(null);
    try {
      await api.assignDebtItem(activeOrg.id, selected.id, assigneeId, notes || undefined);
      setNotes("");
      setNotice("Debt item assigned and moved to in_progress.");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Assignment failed.");
    }
  };

  const handleRemediate = async (status: DebtStatus) => {
    if (!activeOrg || !selected) return;
    setError(null);
    setNotice(null);
    try {
      await api.remediateDebtItem(activeOrg.id, selected.id, {
        status,
        notes: notes || undefined,
      });
      setNotes("");
      setNotice(
        status === "resolved"
          ? "Underlying issue verified as fixed; debt item marked resolved."
          : `Debt item status updated to '${status}'.`
      );
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Remediation update failed.");
    }
  };

  if (!activeOrg) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-8 text-sm text-slate-500 dark:border-slate-800 dark:bg-slate-900">
        Create or select an organization to analyze Knowledge Debt.
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900 dark:text-white">
            Knowledge Debt
          </h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Deterministic, explainable measurement of stale, unverified, contradictory, and undocumented knowledge.
          </p>
        </div>
        {canEdit && (
          <button
            onClick={handleRecalculate}
            disabled={recalculating}
            className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-60"
          >
            <RefreshCw className={`h-4 w-4 ${recalculating ? "animate-spin" : ""}`} />
            {recalculating ? "Recalculating…" : "Recalculate & Snapshot"}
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

      {/* Dashboard Summary */}
      {summary && (
        <div className="space-y-4">
          <div className="grid gap-3 grid-cols-2 sm:grid-cols-5">
            <div className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
              <p className="text-xs text-slate-500">Overall Debt Score</p>
              <div className="mt-1 flex items-baseline gap-2">
                <span className="text-2xl font-bold text-slate-900 dark:text-white">
                  {summary.has_knowledge_records ? summary.overall_score : "—"}
                </span>
                <span className="text-xs font-medium text-indigo-600">{summary.health_band}</span>
              </div>
              {summary.score_delta !== null && (
                <p className="mt-1 flex items-center gap-1 text-[11px] text-slate-500">
                  {summary.score_delta > 0 ? (
                    <TrendingUp className="h-3 w-3 text-red-500" />
                  ) : (
                    <TrendingDown className="h-3 w-3 text-emerald-500" />
                  )}
                  {summary.score_delta > 0 ? `+${summary.score_delta}` : summary.score_delta} vs prior snapshot
                </p>
              )}
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
              <p className="text-xs text-slate-500">Open Debt Items</p>
              <p className="mt-1 text-2xl font-bold">{summary.total_open_items}</p>
              <p className="mt-1 text-[11px] text-slate-400">{summary.total_resolved_items} resolved</p>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
              <p className="text-xs text-slate-500">Critical / High</p>
              <p className="mt-1 text-2xl font-bold text-red-600">
                {summary.critical_count} / {summary.high_count}
              </p>
              <p className="mt-1 text-[11px] text-slate-400">{summary.raw_weighted_points} weighted pts</p>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
              <p className="text-xs text-slate-500">Stale vs Verified Claims</p>
              <p className="mt-1 text-2xl font-bold">
                {summary.stale_claims_count} / {summary.verified_claims_count}
              </p>
              <p className="mt-1 text-[11px] text-slate-400">{summary.affected_claims_count} affected claims</p>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
              <p className="text-xs text-slate-500">Snapshots Recorded</p>
              <p className="mt-1 text-2xl font-bold">{trends.length}</p>
              <p className="mt-1 text-[11px] text-slate-400">
                {summary.has_historical_comparison ? "Trend active" : "Need ≥2 for trend"}
              </p>
            </div>
          </div>

          {/* Category Breakdown + Historical Snapshots */}
          <div className="grid gap-4 lg:grid-cols-12">
            <div className="lg:col-span-8 rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900 space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500 flex items-center gap-1.5">
                  <Activity className="h-3.5 w-3.5 text-indigo-500" /> Category Breakdown
                </h2>
                <span className="text-[11px] text-slate-400">{summary.methodology_summary}</span>
              </div>
              <div className="grid gap-2.5 sm:grid-cols-2">
                {summary.categories.map((c) => (
                  <div
                    key={c.category}
                    className="rounded-lg border border-slate-100 p-3 dark:border-slate-800"
                  >
                    <div className="flex justify-between text-xs font-semibold">
                      <span>{c.label}</span>
                      <span className="text-indigo-600">
                        {c.open_count} open · {c.weighted_points} pts ({c.share_pct}%)
                      </span>
                    </div>
                    <p className="mt-1 text-[11px] text-slate-500">{c.rule_summary}</p>
                  </div>
                ))}
              </div>
            </div>

            <div className="lg:col-span-4 rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900 space-y-2.5">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500 flex items-center gap-1.5">
                <History className="h-3.5 w-3.5 text-indigo-500" /> Historical Snapshots
              </h2>
              {trends.length === 0 ? (
                <p className="text-xs text-slate-500 py-4">
                  No historical snapshots recorded yet. Run &ldquo;Recalculate &amp; Snapshot&rdquo; to capture point-in-time debt.
                </p>
              ) : (
                <div className="space-y-1.5 max-h-56 overflow-y-auto">
                  {trends.map((t) => (
                    <div
                      key={t.id}
                      className="flex items-center justify-between rounded bg-slate-50 px-2.5 py-1.5 text-xs dark:bg-slate-800/60"
                    >
                      <span className="text-slate-500">
                        {new Date(t.captured_at).toLocaleString()}
                      </span>
                      <span className="font-mono font-semibold text-indigo-600">
                        {t.overall_score.toFixed(2)}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Debt Explorer Filters */}
      <div className="flex flex-wrap gap-3">
        <div className="relative flex-1 min-w-[200px]">
          <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && loadAll()}
            placeholder="Search debt items, claims, documents (Enter)…"
            className="w-full rounded-lg border border-slate-200 bg-white pl-9 pr-3 py-2 text-sm dark:border-slate-800 dark:bg-slate-900"
          />
        </div>
        <select
          value={categoryFilter}
          onChange={(e) => setCategoryFilter(e.target.value)}
          className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm dark:border-slate-800 dark:bg-slate-900"
        >
          <option value="">All categories</option>
          {Object.entries(CATEGORY_LABELS).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </select>
        <select
          value={severityFilter}
          onChange={(e) => setSeverityFilter(e.target.value)}
          className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm dark:border-slate-800 dark:bg-slate-900"
        >
          <option value="">All severities</option>
          <option value="critical">critical</option>
          <option value="high">high</option>
          <option value="medium">medium</option>
          <option value="low">low</option>
        </select>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm dark:border-slate-800 dark:bg-slate-900"
        >
          <option value="">All statuses</option>
          <option value="open">open</option>
          <option value="in_progress">in_progress</option>
          <option value="blocked">blocked</option>
          <option value="resolved">resolved</option>
        </select>
      </div>

      {/* Explorer + Investigation Detail */}
      <div className="grid gap-6 lg:grid-cols-12">
        <div className="lg:col-span-5 rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900 overflow-hidden">
          <div className="border-b border-slate-100 px-4 py-2.5 text-xs font-medium text-slate-500 dark:border-slate-800">
            Showing {items.length} of {totalItems} persisted debt items
          </div>
          {loading ? (
            <div className="p-6 text-sm text-slate-500">Loading Knowledge Debt items…</div>
          ) : items.length === 0 ? (
            <div className="p-8 text-center">
              <AlertTriangle className="mx-auto h-8 w-8 text-slate-300 dark:text-slate-600" />
              <p className="mt-2 text-sm text-slate-500">
                No debt items match filters. Run &ldquo;Recalculate &amp; Snapshot&rdquo; to sync items from org records.
              </p>
            </div>
          ) : (
            <div className="divide-y divide-slate-100 dark:divide-slate-800 max-h-[540px] overflow-y-auto">
              {items.map((i) => (
                <button
                  key={i.id}
                  onClick={() => setSelectedId(i.id)}
                  className={`w-full text-left px-4 py-3 ${
                    selectedId === i.id
                      ? "bg-indigo-50/70 dark:bg-indigo-950/40"
                      : "hover:bg-slate-50 dark:hover:bg-slate-800/40"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2 text-[11px]">
                    <span className={`rounded px-1.5 py-0.5 font-semibold uppercase ${SEV_STYLE[i.severity]}`}>
                      {i.severity}
                    </span>
                    <span className="text-slate-400 uppercase font-medium">
                      {CATEGORY_LABELS[i.category]} · {i.status}
                    </span>
                  </div>
                  <p className="mt-1 text-xs font-medium text-slate-900 dark:text-white line-clamp-1">
                    {i.title}
                  </p>
                  <p className="mt-0.5 text-[11px] text-slate-500 line-clamp-2">{i.reason}</p>
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="lg:col-span-7 rounded-xl border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
          {!selected ? (
            <div className="py-12 text-center text-sm text-slate-500">
              Select a debt item to inspect evidence, root cause, and remediation controls.
            </div>
          ) : (
            <div className="space-y-4 text-xs">
              <div className="flex justify-between items-start border-b border-slate-200 pb-3 dark:border-slate-800">
                <div>
                  <span className="font-semibold uppercase text-indigo-600">
                    {CATEGORY_LABELS[selected.category]} · Weight {selected.severity_weight}
                  </span>
                  <h2 className="mt-1 text-base font-semibold text-slate-900 dark:text-white">
                    {selected.title}
                  </h2>
                </div>
                <span className="rounded-full bg-slate-100 px-2.5 py-0.5 font-semibold uppercase dark:bg-slate-800">
                  {selected.status}
                </span>
              </div>

              <div className="space-y-2">
                <p className="text-slate-700 dark:text-slate-300">
                  <strong>Reason:</strong> {selected.reason}
                </p>
                <p className="text-indigo-700 dark:text-indigo-300">
                  <strong>Recommended Action:</strong> {selected.recommended_action}
                </p>
                {selected.document_title && (
                  <p className="text-slate-500">
                    <strong>Source:</strong> {selected.document_title}
                    {selected.document_version_number ? ` (v${selected.document_version_number})` : ""}
                  </p>
                )}
                {selected.evidence_excerpt && (
                  <div className="rounded bg-slate-50 p-2.5 text-slate-600 dark:bg-slate-800/60 dark:text-slate-300">
                    <strong>Evidence Excerpt:</strong> &ldquo;{selected.evidence_excerpt}&rdquo;
                  </div>
                )}
                <div className="flex flex-wrap gap-3 pt-1">
                  {selected.claim_id && (
                    <Link to="/claims" className="text-indigo-600 hover:underline">
                      Open Claim Ledger →
                    </Link>
                  )}
                  {selected.document_id && (
                    <Link to="/documents" className="text-indigo-600 hover:underline">
                      Open Documents →
                    </Link>
                  )}
                  {selected.contradiction_id && (
                    <Link to="/contradictions" className="text-indigo-600 hover:underline">
                      Open Contradiction Court →
                    </Link>
                  )}
                </div>
              </div>

              {canEdit && selected.status !== "resolved" && (
                <div className="space-y-3 border-t border-slate-200 pt-4 dark:border-slate-800">
                  <div className="flex gap-2">
                    <select
                      value={assigneeId}
                      onChange={(e) => setAssigneeId(e.target.value)}
                      className="flex-1 rounded border border-slate-300 px-2.5 py-1.5 dark:border-slate-700 dark:bg-slate-800"
                    >
                      <option value="">Assign owner for remediation…</option>
                      {members.map((m) => (
                        <option key={m.user_id} value={m.user_id}>
                          {m.full_name || m.email} ({m.role})
                        </option>
                      ))}
                    </select>
                    <button
                      onClick={handleAssign}
                      disabled={!assigneeId}
                      className="inline-flex items-center gap-1 rounded border border-slate-200 px-3 py-1.5 font-medium hover:bg-slate-50 dark:border-slate-700"
                    >
                      <UserCheck className="h-3.5 w-3.5" /> Assign
                    </button>
                  </div>
                  <input
                    value={notes}
                    onChange={(e) => setNotes(e.target.value)}
                    placeholder="Remediation notes…"
                    className="w-full rounded border border-slate-300 px-2.5 py-1.5 dark:border-slate-700 dark:bg-slate-800"
                  />
                  <div className="flex flex-wrap gap-2">
                    <button
                      onClick={() => handleRemediate("in_progress")}
                      className="rounded border border-slate-200 px-3 py-1.5 hover:bg-slate-50 dark:border-slate-700"
                    >
                      Mark In Progress
                    </button>
                    <button
                      onClick={() => handleRemediate("blocked")}
                      className="rounded border border-slate-200 px-3 py-1.5 hover:bg-slate-50 dark:border-slate-700"
                    >
                      Mark Blocked
                    </button>
                    <button
                      onClick={() => handleRemediate("resolved")}
                      className="inline-flex items-center gap-1 rounded bg-emerald-600 px-3 py-1.5 text-white hover:bg-emerald-700"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5" /> Verify &amp; Resolve
                    </button>
                  </div>
                </div>
              )}

              <div className="border-t border-slate-200 pt-3 dark:border-slate-800">
                <h3 className="font-semibold uppercase tracking-wider text-slate-500 mb-2">
                  Remediation Audit History ({selected.history.length})
                </h3>
                {selected.history.length === 0 ? (
                  <p className="text-slate-400">No remediation actions recorded yet.</p>
                ) : (
                  <div className="space-y-1.5">
                    {selected.history.map((h, idx) => (
                      <div key={idx} className="rounded bg-slate-50 px-3 py-2 dark:bg-slate-800/60">
                        <span className="font-mono font-medium text-indigo-600">{h.action}</span> by{" "}
                        {h.actor_email || "user"} ·{" "}
                        <span className="text-slate-400">
                          {new Date(h.created_at).toLocaleString()}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
