import { useEffect, useState } from "react";
import {
  Scale,
  ScanSearch,
  AlertCircle,
  CheckCircle2,
  ShieldCheck,
  ShieldAlert,
} from "lucide-react";
import {
  api,
  type ContradictionDetail,
  type ContradictionSeverity,
  type ContradictionStatus,
  type ContradictionSummary,
  type ContradictionType,
  type ReviewDecision,
} from "../lib/api";
import { useOrg } from "../contexts/OrgContext";

const TYPES: ContradictionType[] = ["numerical", "temporal", "authority", "process"];
const SEVERITIES: ContradictionSeverity[] = ["low", "medium", "high", "critical"];
const STATUSES: ContradictionStatus[] = ["open", "reviewing", "confirmed", "dismissed", "resolved"];

export function ContradictionCourtPage() {
  const { activeOrg } = useOrg();
  const [findings, setFindings] = useState<ContradictionSummary[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<ContradictionDetail | null>(null);

  const [statusFilter, setStatusFilter] = useState("");
  const [severityFilter, setSeverityFilter] = useState("");
  const [typeFilter, setTypeFilter] = useState("");

  const [loading, setLoading] = useState(false);
  const [scanning, setScanning] = useState(false);
  const [notes, setNotes] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const canReview = activeOrg && activeOrg.role !== "viewer";

  const fetchFindings = async () => {
    if (!activeOrg) return;
    setLoading(true);
    setError(null);
    try {
      const list = await api.listContradictions(activeOrg.id, {
        status: statusFilter || undefined,
        severity: severityFilter || undefined,
        contradiction_type: typeFilter || undefined,
      });
      setFindings(list);
      if (list.length > 0 && !list.some((f) => f.id === selectedId)) {
        setSelectedId(list[0].id);
      } else if (list.length === 0) {
        setSelectedId(null);
        setDetail(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load contradictions.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    fetchFindings();
  }, [activeOrg?.id, statusFilter, severityFilter, typeFilter]);

  useEffect(() => {
    if (!activeOrg || !selectedId) {
      setDetail(null);
      return;
    }
    api
      .getContradiction(activeOrg.id, selectedId)
      .then(setDetail)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load Case Desk."));
  }, [activeOrg?.id, selectedId]);

  const handleScan = async () => {
    if (!activeOrg) return;
    setScanning(true);
    setError(null);
    setNotice(null);
    try {
      const res = await api.scanContradictions(activeOrg.id);
      setNotice(
        `Scanned ${res.scanned_claims} active claims: ${res.newly_detected} new contradiction(s) detected.`
      );
      await fetchFindings();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Contradiction scan failed.");
    } finally {
      setScanning(false);
    }
  };

  const handleReview = async (decision: ReviewDecision, resolve = false) => {
    if (!activeOrg || !detail) return;
    setError(null);
    setNotice(null);
    try {
      const updated = await api.reviewContradiction(activeOrg.id, detail.id, {
        decision,
        notes: notes || undefined,
        resolve,
      });
      setDetail(updated);
      setNotes("");
      setNotice(`Recorded review '${decision}'${resolve ? " and marked resolved" : ""}.`);
      await fetchFindings();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to submit review.");
    }
  };

  if (!activeOrg) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-8 text-sm text-slate-500 dark:border-slate-800 dark:bg-slate-900">
        Create or select an organization to open Contradiction Court.
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900 dark:text-white">
            Contradiction Court
          </h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Precision-first detection across numerical, temporal, authority, and process conflicts.
          </p>
        </div>

        {canReview && (
          <button
            onClick={handleScan}
            disabled={scanning}
            className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
          >
            <ScanSearch className="h-4 w-4" />
            {scanning ? "Scanning…" : "Scan Claims"}
          </button>
        )}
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
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm dark:border-slate-800 dark:bg-slate-900"
        >
          <option value="">All statuses</option>
          {STATUSES.map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>
        <select
          value={typeFilter}
          onChange={(e) => setTypeFilter(e.target.value)}
          className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm dark:border-slate-800 dark:bg-slate-900"
        >
          <option value="">All types</option>
          {TYPES.map((t) => (
            <option key={t} value={t}>
              {t}
            </option>
          ))}
        </select>
        <select
          value={severityFilter}
          onChange={(e) => setSeverityFilter(e.target.value)}
          className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm dark:border-slate-800 dark:bg-slate-900"
        >
          <option value="">All severities</option>
          {SEVERITIES.map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>
      </div>

      {/* Queue + Case Desk */}
      <div className="grid gap-6 lg:grid-cols-12">
        <div className="lg:col-span-4 rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900 overflow-hidden">
          {loading ? (
            <div className="p-6 text-sm text-slate-500">Loading findings…</div>
          ) : findings.length === 0 ? (
            <div className="p-8 text-center">
              <Scale className="mx-auto h-8 w-8 text-slate-300 dark:text-slate-600" />
              <p className="mt-2 text-sm font-medium text-slate-700 dark:text-slate-300">
                No contradictions found
              </p>
              <p className="mt-1 text-xs text-slate-500">
                Click Scan Claims to run precision-first checks across your Claim Ledger.
              </p>
            </div>
          ) : (
            <div className="divide-y divide-slate-100 dark:divide-slate-800">
              {findings.map((f) => (
                <button
                  key={f.id}
                  onClick={() => setSelectedId(f.id)}
                  className={`w-full text-left px-4 py-3 ${
                    selectedId === f.id
                      ? "bg-indigo-50/70 dark:bg-indigo-950/40"
                      : "hover:bg-slate-50 dark:hover:bg-slate-800/40"
                  }`}
                >
                  <div className="flex items-center justify-between text-xs">
                    <span className="font-mono font-semibold text-indigo-600 dark:text-indigo-400">
                      {f.claim_a_key} vs {f.claim_b_key}
                    </span>
                    <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-semibold uppercase dark:bg-slate-800">
                      {f.status}
                    </span>
                  </div>
                  <p className="mt-1 text-xs text-slate-700 dark:text-slate-300 line-clamp-2">
                    {f.description}
                  </p>
                  <div className="mt-1.5 flex gap-2 text-[10px] text-slate-500">
                    <span>{f.contradiction_type || "unclassified"}</span>
                    <span>·</span>
                    <span>{f.severity}</span>
                    {f.confidence !== null && (
                      <>
                        <span>·</span>
                        <span>{Math.round(f.confidence * 100)}% conf</span>
                      </>
                    )}
                  </div>
                </button>
              ))}
            </div>
          )}
        </div>

        {/* The Case Desk */}
        <div className="lg:col-span-8 rounded-xl border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
          {!detail ? (
            <div className="py-12 text-center text-sm text-slate-500">
              Select a contradiction finding to open The Case Desk.
            </div>
          ) : (
            <div className="space-y-6">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-200 pb-4 dark:border-slate-800">
                <div>
                  <div className="flex items-center gap-2">
                    <span className="text-sm font-semibold text-slate-900 dark:text-white">
                      Case Desk: {detail.claim_a.claim_key} vs {detail.claim_b.claim_key}
                    </span>
                    <span className="rounded bg-amber-50 px-2 py-0.5 text-xs font-medium text-amber-700 dark:bg-amber-950 dark:text-amber-300">
                      {detail.contradiction_type}
                    </span>
                    <span className="rounded bg-slate-100 px-2 py-0.5 text-xs font-medium dark:bg-slate-800">
                      {detail.status}
                    </span>
                  </div>
                  <p className="mt-1 text-sm text-slate-600 dark:text-slate-300">
                    {detail.description}
                  </p>
                </div>
                <div className="text-right text-xs text-slate-500">
                  <div>Method: {detail.detection_method}</div>
                  {detail.confidence !== null && (
                    <div>Confidence: {Math.round(detail.confidence * 100)}%</div>
                  )}
                  {detail.nli_score !== null && <div>NLI Score: {detail.nli_score}</div>}
                </div>
              </div>

              {/* Side-by-Side Comparison */}
              <div className="grid gap-4 md:grid-cols-2">
                {[
                  { label: "Claim A", side: detail.claim_a },
                  { label: "Claim B", side: detail.claim_b },
                ].map(({ label, side }) => (
                  <div
                    key={side.claim_version_id}
                    className="rounded-xl border border-slate-200 p-4 space-y-3 dark:border-slate-800"
                  >
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-mono font-semibold text-indigo-600 dark:text-indigo-400">
                        {label}: {side.claim_key} (v{side.version_number})
                      </span>
                      <span className="rounded bg-slate-100 px-2 py-0.5 text-[10px] dark:bg-slate-800">
                        {side.lifecycle_status}
                      </span>
                    </div>
                    <p className="text-sm font-medium text-slate-900 dark:text-white">
                      {side.statement}
                    </p>
                    <div className="text-xs text-slate-500 space-y-0.5">
                      <div>
                        Value: <span className="font-medium">{side.value || "—"} {side.unit || ""}</span>
                      </div>
                      <div>Scope: {side.condition_scope || "general"}</div>
                      <div>Effective: {side.effective_date || "unspecified"}</div>
                    </div>
                    {side.evidence_spans.map((ev) => (
                      <div
                        key={ev.id}
                        className="rounded bg-slate-50 p-2.5 text-xs dark:bg-slate-800/60"
                      >
                        <div className="flex items-center justify-between mb-1 text-[11px] text-slate-500">
                          <span>{ev.document_title || "Source"} ({ev.locator})</span>
                          {ev.integrity_ok ? (
                            <ShieldCheck className="h-3.5 w-3.5 text-emerald-600" />
                          ) : (
                            <ShieldAlert className="h-3.5 w-3.5 text-red-600" />
                          )}
                        </div>
                        <p className="italic text-slate-600 dark:text-slate-300">
                          &ldquo;{ev.excerpt}&rdquo;
                        </p>
                      </div>
                    ))}
                  </div>
                ))}
              </div>

              {/* Human Review Actions */}
              {canReview && (
                <div className="rounded-xl border border-slate-200 p-4 space-y-3 dark:border-slate-800">
                  <textarea
                    rows={2}
                    value={notes}
                    onChange={(e) => setNotes(e.target.value)}
                    placeholder="Reviewer notes, explanation, or resolution rationale…"
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-800"
                  />
                  <div className="flex flex-wrap gap-2">
                    <button
                      onClick={() => handleReview("confirm")}
                      className="rounded-lg bg-red-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-red-700"
                    >
                      Confirm Conflict
                    </button>
                    <button
                      onClick={() => handleReview("dismiss")}
                      className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium hover:bg-slate-50 dark:border-slate-700 dark:hover:bg-slate-800"
                    >
                      Dismiss (False Positive)
                    </button>
                    <button
                      onClick={() => handleReview("needs_more_evidence")}
                      className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium hover:bg-slate-50 dark:border-slate-700 dark:hover:bg-slate-800"
                    >
                      Needs More Evidence
                    </button>
                    <button
                      onClick={() => handleReview("defer")}
                      className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium hover:bg-slate-50 dark:border-slate-700 dark:hover:bg-slate-800"
                    >
                      Defer
                    </button>
                    <button
                      onClick={() => handleReview("confirm", true)}
                      className="rounded-lg bg-emerald-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-700"
                    >
                      Mark Resolved
                    </button>
                  </div>
                </div>
              )}

              {/* Review History */}
              <div>
                <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-2">
                  Review History ({detail.reviews.length})
                </h3>
                {detail.reviews.length === 0 ? (
                  <p className="text-xs text-slate-500">No reviews recorded yet.</p>
                ) : (
                  <div className="space-y-2">
                    {detail.reviews.map((r) => (
                      <div
                        key={r.id}
                        className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2 text-xs dark:bg-slate-800/60"
                      >
                        <div>
                          <span className="font-semibold uppercase">{r.decision}</span> by{" "}
                          <span>{r.reviewer_email || "reviewer"}</span>
                          {r.notes && <span className="ml-2 text-slate-500">— {r.notes}</span>}
                        </div>
                        <span className="text-slate-400">
                          {new Date(r.created_at).toLocaleString()}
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
