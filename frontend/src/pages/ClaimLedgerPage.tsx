import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  BookOpenCheck,
  Search,
  AlertCircle,
  CheckCircle2,
  ShieldCheck,
  ShieldAlert,
  FileText,
  Clock,
  GitCommit,
  Plus,
} from "lucide-react";
import {
  api,
  type ClaimDetail,
  type ClaimKind,
  type ClaimLifecycleStatus,
  type ClaimSummary,
} from "../lib/api";
import { useOrg } from "../contexts/OrgContext";

const STATUSES: ClaimLifecycleStatus[] = [
  "draft",
  "proposed",
  "under_review",
  "verified",
  "active",
  "disputed",
  "superseded",
  "retired",
  "expired",
];

const KINDS: ClaimKind[] = [
  "fact",
  "policy",
  "decision",
  "metric",
  "assumption",
  "obligation",
];

const STATUS_BADGE: Record<ClaimLifecycleStatus, string> = {
  draft: "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300",
  proposed: "bg-amber-50 text-amber-700 dark:bg-amber-950 dark:text-amber-300",
  under_review: "bg-blue-50 text-blue-700 dark:bg-blue-950 dark:text-blue-300",
  verified: "bg-teal-50 text-teal-700 dark:bg-teal-950 dark:text-teal-300",
  active: "bg-emerald-50 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300",
  disputed: "bg-red-50 text-red-700 dark:bg-red-950 dark:text-red-300",
  superseded: "bg-purple-50 text-purple-700 dark:bg-purple-950 dark:text-purple-300",
  retired: "bg-slate-200 text-slate-500 dark:bg-slate-800 dark:text-slate-500",
  expired: "bg-orange-50 text-orange-700 dark:bg-orange-950 dark:text-orange-300",
};

export function ClaimLedgerPage() {
  const { activeOrg } = useOrg();
  const [claims, setClaims] = useState<ClaimSummary[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<ClaimDetail | null>(null);

  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [kindFilter, setKindFilter] = useState("");

  const [loading, setLoading] = useState(false);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<"overview" | "versions" | "lifecycle">("overview");
  const [transitionReason, setTransitionReason] = useState("");

  // New version form
  const [showNewVer, setShowNewVer] = useState(false);
  const [verStatement, setVerStatement] = useState("");
  const [verKind, setVerKind] = useState<ClaimKind>("policy");
  const [verValue, setVerValue] = useState("");
  const [verUnit, setVerUnit] = useState("");
  const [verScope, setVerScope] = useState("");

  const canEdit =
    activeOrg?.role === "owner" ||
    activeOrg?.role === "admin" ||
    activeOrg?.role === "editor";

  const fetchClaims = async () => {
    if (!activeOrg) return;
    setLoading(true);
    setError(null);
    try {
      const list = await api.listClaims(activeOrg.id, {
        search: search || undefined,
        status: statusFilter || undefined,
        kind: kindFilter || undefined,
      });
      setClaims(list);
      if (list.length > 0 && !list.some((c) => c.id === selectedId)) {
        setSelectedId(list[0].id);
      } else if (list.length === 0) {
        setSelectedId(null);
        setDetail(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load claims.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchClaims();
  }, [activeOrg?.id, statusFilter, kindFilter]);

  useEffect(() => {
    if (!activeOrg || !selectedId) {
      setDetail(null);
      return;
    }
    setLoadingDetail(true);
    api
      .getClaim(activeOrg.id, selectedId)
      .then((d) => {
        setDetail(d);
        setVerStatement(d.statement || "");
        setVerKind((d.claim_kind as ClaimKind) || "policy");
        setVerValue(d.value || "");
        setVerUnit(d.unit || "");
        setVerScope(d.condition_scope || "");
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load claim detail."))
      .finally(() => setLoadingDetail(false));
  }, [activeOrg?.id, selectedId]);

  const handleTransition = async (toStatus: ClaimLifecycleStatus) => {
    if (!activeOrg || !detail) return;
    setError(null);
    setNotice(null);
    try {
      const updated = await api.transitionClaim(activeOrg.id, detail.id, {
        to_status: toStatus,
        reason: transitionReason || undefined,
      });
      setDetail(updated);
      setTransitionReason("");
      setNotice(`Transitioned ${updated.claim_key} to '${updated.lifecycle_status}'.`);
      await fetchClaims();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Transition failed.");
    }
  };

  const handleCreateVersion = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeOrg || !detail) return;
    setError(null);
    setNotice(null);
    try {
      const updated = await api.createClaimVersion(activeOrg.id, detail.id, {
        statement: verStatement,
        claim_kind: verKind,
        confidence: detail.confidence ?? 0.85,
        subject: detail.subject || undefined,
        predicate: detail.predicate || undefined,
        value: verValue || undefined,
        unit: verUnit || undefined,
        condition_scope: verScope || undefined,
      });
      setDetail(updated);
      setShowNewVer(false);
      setNotice(`Created version v${updated.current_version?.version_number} for ${updated.claim_key}.`);
      await fetchClaims();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create claim version.");
    }
  };

  if (!activeOrg) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-8 text-sm text-slate-500 dark:border-slate-800 dark:bg-slate-900">
        Create or select an organization to view the Claim Ledger.
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold text-slate-900 dark:text-white">
          Claim Ledger
        </h1>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Structured business claims, exact source evidence spans, version history, and lifecycle governance.
        </p>
      </div>

      {error && (
        <div className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700 dark:border-red-900/50 dark:bg-red-950/40 dark:text-red-300">
          <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
          <span>{error}</span>
        </div>
      )}
      {notice && (
        <div className="flex items-start gap-2 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800 dark:border-emerald-900/50 dark:bg-emerald-950/40 dark:text-emerald-200">
          <CheckCircle2 className="h-4 w-4 shrink-0 mt-0.5" />
          <span>{notice}</span>
        </div>
      )}

      {/* Filters */}
      <div className="flex flex-wrap gap-3">
        <div className="relative flex-1 min-w-[220px]">
          <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && fetchClaims()}
            placeholder="Search claims by key, subject, or statement (Enter)…"
            className="w-full rounded-lg border border-slate-200 bg-white pl-9 pr-3 py-2 text-sm dark:border-slate-800 dark:bg-slate-900"
          />
        </div>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm dark:border-slate-800 dark:bg-slate-900"
        >
          <option value="">All lifecycle states</option>
          {STATUSES.map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>
        <select
          value={kindFilter}
          onChange={(e) => setKindFilter(e.target.value)}
          className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm dark:border-slate-800 dark:bg-slate-900"
        >
          <option value="">All kinds</option>
          {KINDS.map((k) => (
            <option key={k} value={k}>
              {k}
            </option>
          ))}
        </select>
      </div>

      {/* Master-Detail */}
      <div className="grid gap-6 lg:grid-cols-12">
        <div className="lg:col-span-5 rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900 overflow-hidden">
          {loading ? (
            <div className="p-6 text-sm text-slate-500">Loading claims…</div>
          ) : claims.length === 0 ? (
            <div className="p-8 text-center">
              <BookOpenCheck className="mx-auto h-8 w-8 text-slate-300 dark:text-slate-600" />
              <p className="mt-2 text-sm font-medium text-slate-700 dark:text-slate-300">
                No claims yet
              </p>
              <p className="mt-1 text-xs text-slate-500">
                Upload a document in{" "}
                <Link to="/documents" className="text-indigo-600 hover:underline">
                  Documents
                </Link>{" "}
                and click Extract Claims.
              </p>
            </div>
          ) : (
            <div className="divide-y divide-slate-100 dark:divide-slate-800 max-h-[680px] overflow-y-auto">
              {claims.map((c) => (
                <button
                  key={c.id}
                  onClick={() => setSelectedId(c.id)}
                  className={`w-full text-left px-4 py-3 transition-colors ${
                    selectedId === c.id
                      ? "bg-indigo-50/70 dark:bg-indigo-950/40"
                      : "hover:bg-slate-50 dark:hover:bg-slate-800/40"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-xs font-semibold text-indigo-600 dark:text-indigo-400">
                      {c.claim_key}
                    </span>
                    <span
                      className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                        STATUS_BADGE[c.lifecycle_status]
                      }`}
                    >
                      {c.lifecycle_status}
                    </span>
                  </div>
                  <p className="mt-1 text-sm text-slate-900 dark:text-white line-clamp-2">
                    {c.statement}
                  </p>
                  <div className="mt-1.5 flex items-center gap-3 text-[11px] text-slate-500">
                    <span>{c.claim_kind}</span>
                    <span>·</span>
                    <span>{Math.round((c.confidence ?? 0) * 100)}% conf</span>
                    <span>·</span>
                    <span>v{c.version_count}</span>
                  </div>
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="lg:col-span-7 rounded-xl border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
          {loadingDetail ? (
            <div className="text-sm text-slate-500">Loading claim details…</div>
          ) : !detail ? (
            <div className="py-12 text-center text-sm text-slate-500">
              Select a claim to inspect structured fields, evidence spans, and lifecycle transitions.
            </div>
          ) : (
            <div className="space-y-5">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-sm font-bold text-indigo-600 dark:text-indigo-400">
                      {detail.claim_key}
                    </span>
                    <span
                      className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${
                        STATUS_BADGE[detail.lifecycle_status]
                      }`}
                    >
                      {detail.lifecycle_status}
                    </span>
                  </div>
                  <p className="mt-2 text-base font-medium text-slate-900 dark:text-white">
                    {detail.statement}
                  </p>
                </div>

                {canEdit && (
                  <button
                    onClick={() => setShowNewVer((s) => !s)}
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:text-slate-200"
                  >
                    <Plus className="h-3.5 w-3.5" />
                    New Version
                  </button>
                )}
              </div>

              {showNewVer && (
                <form
                  onSubmit={handleCreateVersion}
                  className="rounded-lg border border-slate-200 bg-slate-50 p-4 space-y-3 dark:border-slate-800 dark:bg-slate-800/40"
                >
                  <textarea
                    required
                    rows={2}
                    value={verStatement}
                    onChange={(e) => setVerStatement(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-900"
                  />
                  <div className="grid gap-2 sm:grid-cols-3">
                    <input
                      value={verValue}
                      onChange={(e) => setVerValue(e.target.value)}
                      placeholder="Value (e.g. 14)"
                      className="rounded border border-slate-300 px-2.5 py-1.5 text-xs dark:border-slate-700 dark:bg-slate-900"
                    />
                    <input
                      value={verUnit}
                      onChange={(e) => setVerUnit(e.target.value)}
                      placeholder="Unit (e.g. days)"
                      className="rounded border border-slate-300 px-2.5 py-1.5 text-xs dark:border-slate-700 dark:bg-slate-900"
                    />
                    <input
                      value={verScope}
                      onChange={(e) => setVerScope(e.target.value)}
                      placeholder="Scope"
                      className="rounded border border-slate-300 px-2.5 py-1.5 text-xs dark:border-slate-700 dark:bg-slate-900"
                    />
                  </div>
                  <div className="flex justify-end gap-2">
                    <button
                      type="button"
                      onClick={() => setShowNewVer(false)}
                      className="rounded px-3 py-1.5 text-xs text-slate-600"
                    >
                      Cancel
                    </button>
                    <button
                      type="submit"
                      className="rounded bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-700"
                    >
                      Save Version
                    </button>
                  </div>
                </form>
              )}

              {/* Lifecycle Transitions */}
              {canEdit && detail.allowed_transitions.length > 0 && (
                <div className="rounded-lg border border-slate-200 p-3 dark:border-slate-800 space-y-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <input
                      value={transitionReason}
                      onChange={(e) => setTransitionReason(e.target.value)}
                      placeholder="Transition reason (optional)…"
                      className="flex-1 min-w-[180px] rounded border border-slate-200 px-2.5 py-1 text-xs dark:border-slate-700 dark:bg-slate-800"
                    />
                    {detail.allowed_transitions.map((nextStatus) => (
                      <button
                        key={nextStatus}
                        onClick={() => handleTransition(nextStatus)}
                        className="rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-indigo-50 hover:text-indigo-700 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-200"
                      >
                        → {nextStatus}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {/* Tabs */}
              <div className="flex gap-4 border-b border-slate-200 dark:border-slate-800 text-sm">
                <button
                  onClick={() => setActiveTab("overview")}
                  className={`pb-2 font-medium ${
                    activeTab === "overview"
                      ? "border-b-2 border-indigo-600 text-indigo-600"
                      : "text-slate-500"
                  }`}
                >
                  Structured &amp; Evidence ({detail.evidence_spans.length})
                </button>
                <button
                  onClick={() => setActiveTab("versions")}
                  className={`pb-2 font-medium flex items-center gap-1 ${
                    activeTab === "versions"
                      ? "border-b-2 border-indigo-600 text-indigo-600"
                      : "text-slate-500"
                  }`}
                >
                  <Clock className="h-3.5 w-3.5" />
                  Versions ({detail.versions.length})
                </button>
                <button
                  onClick={() => setActiveTab("lifecycle")}
                  className={`pb-2 font-medium flex items-center gap-1 ${
                    activeTab === "lifecycle"
                      ? "border-b-2 border-indigo-600 text-indigo-600"
                      : "text-slate-500"
                  }`}
                >
                  <GitCommit className="h-3.5 w-3.5" />
                  Lifecycle ({detail.lifecycle_events.length})
                </button>
              </div>

              {activeTab === "overview" && (
                <div className="space-y-4">
                  <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 text-xs">
                    <div className="rounded-lg bg-slate-50 p-2.5 dark:bg-slate-800/60">
                      <span className="text-slate-400 block">Subject</span>
                      <span className="font-medium">{detail.subject || "—"}</span>
                    </div>
                    <div className="rounded-lg bg-slate-50 p-2.5 dark:bg-slate-800/60">
                      <span className="text-slate-400 block">Predicate</span>
                      <span className="font-mono font-medium">{detail.predicate || "—"}</span>
                    </div>
                    <div className="rounded-lg bg-slate-50 p-2.5 dark:bg-slate-800/60">
                      <span className="text-slate-400 block">Value &amp; Unit</span>
                      <span className="font-medium">
                        {detail.value ? `${detail.value} ${detail.unit || ""}` : "—"}
                      </span>
                    </div>
                    <div className="rounded-lg bg-slate-50 p-2.5 dark:bg-slate-800/60">
                      <span className="text-slate-400 block">Scope / Condition</span>
                      <span className="font-medium">{detail.condition_scope || "—"}</span>
                    </div>
                    <div className="rounded-lg bg-slate-50 p-2.5 dark:bg-slate-800/60">
                      <span className="text-slate-400 block">Effective Date</span>
                      <span className="font-medium">{detail.effective_date || "—"}</span>
                    </div>
                    <div className="rounded-lg bg-slate-50 p-2.5 dark:bg-slate-800/60">
                      <span className="text-slate-400 block">Confidence</span>
                      <span className="font-medium">
                        {Math.round((detail.confidence ?? 0) * 100)}%
                      </span>
                    </div>
                  </div>

                  <div className="space-y-2">
                    <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500">
                      Source Evidence
                    </h3>
                    {detail.evidence_spans.map((ev) => (
                      <div
                        key={ev.id}
                        className="rounded-lg border border-slate-200 p-3 text-xs dark:border-slate-800"
                      >
                        <div className="flex items-center justify-between mb-1.5">
                          <Link
                            to="/documents"
                            className="inline-flex items-center gap-1 font-medium text-indigo-600 hover:underline dark:text-indigo-400"
                          >
                            <FileText className="h-3.5 w-3.5" />
                            {ev.document_title || "Source Document"} ({ev.locator || "span"})
                          </Link>
                          {ev.integrity_ok ? (
                            <span className="inline-flex items-center gap-1 text-emerald-600">
                              <ShieldCheck className="h-3.5 w-3.5" /> Verified SHA-256
                            </span>
                          ) : (
                            <span className="inline-flex items-center gap-1 text-red-600">
                              <ShieldAlert className="h-3.5 w-3.5" /> Broken Span
                            </span>
                          )}
                        </div>
                        <blockquote className="border-l-2 border-indigo-400 pl-3 italic text-slate-600 dark:text-slate-300">
                          &ldquo;{ev.excerpt}&rdquo;
                        </blockquote>
                        <p className="mt-1 font-mono text-[10px] text-slate-400">
                          chars {ev.char_start}–{ev.char_end} · {ev.excerpt_sha256.slice(0, 16)}…
                        </p>
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {activeTab === "versions" && (
                <div className="space-y-2">
                  {detail.versions.map((v) => (
                    <div
                      key={v.id}
                      className="rounded-lg border border-slate-200 p-3 text-xs dark:border-slate-800"
                    >
                      <div className="flex justify-between font-semibold">
                        <span>Version v{v.version_number}</span>
                        <span>{Math.round(v.confidence * 100)}% conf</span>
                      </div>
                      <p className="mt-1 text-slate-700 dark:text-slate-300">{v.statement}</p>
                      <p className="mt-1 text-slate-400">
                        Valid from {new Date(v.valid_from).toLocaleString()}
                        {v.valid_until ? ` until ${new Date(v.valid_until).toLocaleString()}` : " (active)"}
                      </p>
                    </div>
                  ))}
                </div>
              )}

              {activeTab === "lifecycle" && (
                <div className="space-y-2">
                  {detail.lifecycle_events.length === 0 ? (
                    <p className="text-xs text-slate-500">No lifecycle transitions recorded yet.</p>
                  ) : (
                    detail.lifecycle_events.map((ev) => (
                      <div
                        key={ev.id}
                        className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2 text-xs dark:bg-slate-800/60"
                      >
                        <div>
                          <span className="font-medium">
                            {ev.from_status || "init"} → {ev.to_status}
                          </span>
                          {ev.reason && <span className="ml-2 text-slate-500">({ev.reason})</span>}
                        </div>
                        <span className="text-slate-400">
                          {new Date(ev.occurred_at).toLocaleString()}
                        </span>
                      </div>
                    ))
                  )}
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
