import React, { useEffect, useState } from "react";
import {
  CheckSquare,
  Plus,
  Search,
  ThumbsUp,
  ThumbsDown,
  UserCheck,
  Sparkles,
  History,
  CheckCircle2,
} from "lucide-react";
import {
  api,
  type ClaimSummary,
  type ContradictionSummary,
  type FeedbackAnalytics,
  type FeedbackItem,
  type FeedbackStatus,
  type FeedbackTargetType,
  type KnowledgeAnswer,
  type OrgMember,
} from "../lib/api";
import { useOrg } from "../contexts/OrgContext";

const STATUSES: FeedbackStatus[] = [
  "pending",
  "assigned",
  "accepted",
  "dismissed",
  "corrected",
  "approved",
];

export function ReviewsAndFeedbackPage() {
  const { activeOrg } = useOrg();
  const [items, setItems] = useState<FeedbackItem[]>([]);
  const [analytics, setAnalytics] = useState<FeedbackAnalytics | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const [claims, setClaims] = useState<ClaimSummary[]>([]);
  const [answers, setAnswers] = useState<KnowledgeAnswer[]>([]);
  const [contradictions, setContradictions] = useState<ContradictionSummary[]>([]);
  const [members, setMembers] = useState<OrgMember[]>([]);

  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [targetFilter, setTargetFilter] = useState("");

  const [showCreate, setShowCreate] = useState(false);
  const [targetType, setTargetType] = useState<FeedbackTargetType>("claim");
  const [targetId, setTargetId] = useState("");
  const [isHelpful, setIsHelpful] = useState<boolean>(false);
  const [isFalsePositive, setIsFalsePositive] = useState(false);
  const [comment, setComment] = useState("");
  const [correctionText, setCorrectionText] = useState("");
  const [proposedValue, setProposedValue] = useState("");
  const [proposedUnit, setProposedUnit] = useState("");

  const [assigneeId, setAssigneeId] = useState("");
  const [reviewNotes, setReviewNotes] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const canReview = activeOrg && activeOrg.role !== "viewer";
  const canApprove = activeOrg?.role === "owner" || activeOrg?.role === "admin";

  const loadAll = async () => {
    if (!activeOrg) return;
    setLoading(true);
    setError(null);
    try {
      const [list, stats] = await Promise.all([
        api.listFeedback(activeOrg.id, {
          status: statusFilter || undefined,
          target_type: targetFilter || undefined,
          search: search || undefined,
        }),
        api.getFeedbackAnalytics(activeOrg.id),
      ]);
      setItems(list);
      setAnalytics(stats);
      if (list.length > 0 && !list.some((i) => i.id === selectedId)) {
        setSelectedId(list[0].id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load feedback.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!activeOrg) return;
    loadAll();
    Promise.all([
      api.listClaims(activeOrg.id),
      api.listAnswers(activeOrg.id),
      api.listContradictions(activeOrg.id),
      api.listMembers(activeOrg.id),
    ])
      .then(([c, a, x, m]) => {
        setClaims(c);
        setAnswers(a);
        setContradictions(x);
        setMembers(m);
      })
      .catch(() => {});
  }, [activeOrg?.id, statusFilter, targetFilter]);

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeOrg || !targetId) return;
    setError(null);
    setNotice(null);
    try {
      const created = await api.createFeedback(activeOrg.id, {
        target_type: targetType,
        target_id: targetId,
        is_helpful: isHelpful,
        is_false_positive: isFalsePositive,
        comment: comment || undefined,
        correction_text: correctionText || undefined,
        proposed_value: proposedValue || undefined,
        proposed_unit: proposedUnit || undefined,
      });
      setShowCreate(false);
      setComment("");
      setCorrectionText("");
      setProposedValue("");
      setProposedUnit("");
      setSelectedId(created.id);
      setNotice("Feedback submitted and recorded in audit trail.");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to submit feedback.");
    }
  };

  const selected = items.find((i) => i.id === selectedId) ?? null;

  const handleAssign = async () => {
    if (!activeOrg || !selected || !assigneeId) return;
    setError(null);
    try {
      await api.assignFeedback(activeOrg.id, selected.id, assigneeId);
      setNotice("Feedback assigned.");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Assignment failed.");
    }
  };

  const handleReview = async (status: FeedbackStatus) => {
    if (!activeOrg || !selected) return;
    setError(null);
    try {
      await api.reviewFeedback(activeOrg.id, selected.id, {
        status,
        notes: reviewNotes || undefined,
      });
      setReviewNotes("");
      setNotice(`Marked feedback as '${status}'.`);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Review update failed.");
    }
  };

  const handleApproveCorrection = async () => {
    if (!activeOrg || !selected) return;
    setError(null);
    try {
      await api.approveFeedbackCorrection(activeOrg.id, selected.id, reviewNotes || undefined);
      setReviewNotes("");
      setNotice("Correction approved and applied as a new claim version.");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Approval failed.");
    }
  };

  if (!activeOrg) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-8 text-sm text-slate-500 dark:border-slate-800 dark:bg-slate-900">
        Create or select an organization to manage Reviews &amp; Human Feedback.
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900 dark:text-white">
            Reviews &amp; Human Feedback Learning
          </h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Review AI findings, submit controlled corrections, assign reviewers, and surface prompt/threshold improvements.
          </p>
        </div>
        {canReview && (
          <button
            onClick={() => setShowCreate((s) => !s)}
            className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700"
          >
            <Plus className="h-4 w-4" /> Submit Feedback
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

      {/* Analytics Summary */}
      {analytics && (
        <div className="space-y-3">
          <div className="grid gap-3 grid-cols-2 sm:grid-cols-5">
            <div className="rounded-xl border border-slate-200 bg-white p-3.5 dark:border-slate-800 dark:bg-slate-900">
              <p className="text-xs text-slate-500">Total Feedback</p>
              <p className="mt-1 text-xl font-semibold">{analytics.total_feedback}</p>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-3.5 dark:border-slate-800 dark:bg-slate-900">
              <p className="text-xs text-slate-500">Pending / Assigned</p>
              <p className="mt-1 text-xl font-semibold text-amber-600">{analytics.pending_count}</p>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-3.5 dark:border-slate-800 dark:bg-slate-900">
              <p className="text-xs text-slate-500">Accepted</p>
              <p className="mt-1 text-xl font-semibold text-emerald-600">{analytics.accepted_count}</p>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-3.5 dark:border-slate-800 dark:bg-slate-900">
              <p className="text-xs text-slate-500">False Positives</p>
              <p className="mt-1 text-xl font-semibold text-red-600">{analytics.false_positive_count}</p>
            </div>
            <div className="rounded-xl border border-slate-200 bg-white p-3.5 dark:border-slate-800 dark:bg-slate-900">
              <p className="text-xs text-slate-500">Approved Corrections</p>
              <p className="mt-1 text-xl font-semibold text-indigo-600">{analytics.approved_count}</p>
            </div>
          </div>

          {analytics.recommendations.length > 0 && (
            <div className="rounded-xl border border-indigo-200 bg-indigo-50/40 p-4 space-y-1.5 dark:border-indigo-900 dark:bg-indigo-950/20">
              <h2 className="text-xs font-semibold uppercase tracking-wider text-indigo-700 dark:text-indigo-300 flex items-center gap-1.5">
                <Sparkles className="h-4 w-4" /> Controlled Learning Recommendations
              </h2>
              {analytics.recommendations.map((r, idx) => (
                <p key={idx} className="text-xs text-slate-700 dark:text-slate-300">
                  <strong>{r.area}:</strong> {r.recommendation} <span className="text-slate-400">({r.signal})</span>
                </p>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Submit Feedback Form */}
      {showCreate && canReview && (
        <form
          onSubmit={handleCreate}
          className="rounded-xl border border-slate-200 bg-white p-5 space-y-3 text-sm dark:border-slate-800 dark:bg-slate-900"
        >
          <div className="grid gap-3 sm:grid-cols-3">
            <select
              value={targetType}
              onChange={(e) => {
                setTargetType(e.target.value as FeedbackTargetType);
                setTargetId("");
              }}
              className="rounded-lg border border-slate-300 px-3 py-2 dark:border-slate-700 dark:bg-slate-800"
            >
              <option value="claim">Claim</option>
              <option value="answer">Knowledge Answer</option>
              <option value="contradiction">Contradiction</option>
              <option value="citation">Evidence / Citation</option>
            </select>
            {targetType === "citation" ? (
              <input
                required
                value={targetId}
                onChange={(e) => setTargetId(e.target.value)}
                placeholder="Evidence Span UUID…"
                className="sm:col-span-2 rounded-lg border border-slate-300 px-3 py-2 font-mono text-xs dark:border-slate-700 dark:bg-slate-800"
              />
            ) : (
              <select
                required
                value={targetId}
                onChange={(e) => setTargetId(e.target.value)}
                className="sm:col-span-2 rounded-lg border border-slate-300 px-3 py-2 dark:border-slate-700 dark:bg-slate-800"
              >
                <option value="">Select {targetType}…</option>
                {targetType === "claim" &&
                  claims.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.claim_key}: {(c.statement || "").slice(0, 60)}
                    </option>
                  ))}
                {targetType === "answer" &&
                  answers.map((a) => (
                    <option key={a.answer_id} value={a.answer_id}>
                      {a.question_text.slice(0, 60)}
                    </option>
                  ))}
                {targetType === "contradiction" &&
                  contradictions.map((x) => (
                    <option key={x.id} value={x.id}>
                      {x.claim_a_key} vs {x.claim_b_key}
                    </option>
                  ))}
              </select>
            )}
          </div>
          <div className="flex flex-wrap gap-4 text-xs">
            <label className="inline-flex items-center gap-1.5">
              <input
                type="checkbox"
                checked={isHelpful}
                onChange={(e) => setIsHelpful(e.target.checked)}
              />
              Helpful / Accurate
            </label>
            <label className="inline-flex items-center gap-1.5">
              <input
                type="checkbox"
                checked={isFalsePositive}
                onChange={(e) => setIsFalsePositive(e.target.checked)}
              />
              Flag as False Positive
            </label>
          </div>
          <input
            value={comment}
            onChange={(e) => setComment(e.target.value)}
            placeholder="Feedback reason or explanation…"
            className="w-full rounded-lg border border-slate-300 px-3 py-2 dark:border-slate-700 dark:bg-slate-800"
          />
          <div className="grid gap-2 sm:grid-cols-3">
            <input
              value={correctionText}
              onChange={(e) => setCorrectionText(e.target.value)}
              placeholder="Optional corrected statement…"
              className="sm:col-span-1 rounded-lg border border-slate-300 px-3 py-2 text-xs dark:border-slate-700 dark:bg-slate-800"
            />
            <input
              value={proposedValue}
              onChange={(e) => setProposedValue(e.target.value)}
              placeholder="Proposed value (e.g. 14)"
              className="rounded-lg border border-slate-300 px-3 py-2 text-xs dark:border-slate-700 dark:bg-slate-800"
            />
            <input
              value={proposedUnit}
              onChange={(e) => setProposedUnit(e.target.value)}
              placeholder="Proposed unit (e.g. days)"
              className="rounded-lg border border-slate-300 px-3 py-2 text-xs dark:border-slate-700 dark:bg-slate-800"
            />
          </div>
          <button
            type="submit"
            className="rounded-lg bg-indigo-600 px-4 py-2 text-xs font-medium text-white hover:bg-indigo-700"
          >
            Submit Feedback
          </button>
        </form>
      )}

      {/* Search & Filters */}
      <div className="flex flex-wrap gap-3">
        <div className="relative flex-1 min-w-[200px]">
          <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && loadAll()}
            placeholder="Search feedback (Enter)…"
            className="w-full rounded-lg border border-slate-200 bg-white pl-9 pr-3 py-2 text-sm dark:border-slate-800 dark:bg-slate-900"
          />
        </div>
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
          value={targetFilter}
          onChange={(e) => setTargetFilter(e.target.value)}
          className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm dark:border-slate-800 dark:bg-slate-900"
        >
          <option value="">All targets</option>
          <option value="claim">claim</option>
          <option value="answer">answer</option>
          <option value="contradiction">contradiction</option>
          <option value="citation">citation</option>
        </select>
      </div>

      {/* Queue + Detail */}
      <div className="grid gap-6 lg:grid-cols-12">
        <div className="lg:col-span-5 rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900 overflow-hidden">
          {loading ? (
            <div className="p-6 text-sm text-slate-500">Loading feedback…</div>
          ) : items.length === 0 ? (
            <div className="p-8 text-center">
              <CheckSquare className="mx-auto h-8 w-8 text-slate-300 dark:text-slate-600" />
              <p className="mt-2 text-sm text-slate-500">No feedback items yet.</p>
            </div>
          ) : (
            <div className="divide-y divide-slate-100 dark:divide-slate-800">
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
                  <div className="flex justify-between text-xs">
                    <span className="font-semibold uppercase text-indigo-600">
                      {i.target_type}: {i.target_label}
                    </span>
                    <span className="rounded bg-slate-100 px-2 py-0.5 text-[10px] font-semibold uppercase dark:bg-slate-800">
                      {i.status}
                    </span>
                  </div>
                  <p className="mt-1 text-xs text-slate-700 dark:text-slate-300 line-clamp-2">
                    {i.correction_text || i.comment || "Rating/Flag submitted"}
                  </p>
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="lg:col-span-7 rounded-xl border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
          {!selected ? (
            <div className="py-12 text-center text-sm text-slate-500">
              Select a feedback item to review, assign, or approve corrections.
            </div>
          ) : (
            <div className="space-y-5 text-xs">
              <div className="flex justify-between items-start border-b border-slate-200 pb-3 dark:border-slate-800">
                <div>
                  <span className="font-semibold uppercase text-indigo-600">
                    {selected.target_type} · {selected.target_label}
                  </span>
                  <p className="mt-1 text-sm text-slate-800 dark:text-slate-200">
                    {selected.comment || "No comment provided."}
                  </p>
                </div>
                <span className="rounded-full bg-slate-100 px-2.5 py-0.5 font-semibold uppercase dark:bg-slate-800">
                  {selected.status}
                </span>
              </div>

              {selected.correction_text && (
                <div className="rounded-lg border border-amber-200 bg-amber-50/60 p-3 dark:border-amber-900 dark:bg-amber-950/20">
                  <span className="font-semibold block text-amber-800 dark:text-amber-300">
                    Proposed Correction:
                  </span>
                  <p className="mt-1 text-slate-800 dark:text-slate-200">{selected.correction_text}</p>
                  {selected.proposed_value && (
                    <p className="mt-1 font-mono text-slate-500">
                      Value: {selected.proposed_value} {selected.proposed_unit || ""}
                    </p>
                  )}
                </div>
              )}

              {canReview && selected.status !== "approved" && selected.status !== "dismissed" && (
                <div className="space-y-3">
                  <div className="flex gap-2">
                    <select
                      value={assigneeId}
                      onChange={(e) => setAssigneeId(e.target.value)}
                      className="flex-1 rounded border border-slate-300 px-2.5 py-1.5 dark:border-slate-700 dark:bg-slate-800"
                    >
                      <option value="">Assign reviewer…</option>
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
                    value={reviewNotes}
                    onChange={(e) => setReviewNotes(e.target.value)}
                    placeholder="Review notes…"
                    className="w-full rounded border border-slate-300 px-2.5 py-1.5 dark:border-slate-700 dark:bg-slate-800"
                  />

                  <div className="flex flex-wrap gap-2">
                    <button
                      onClick={() => handleReview("accepted")}
                      className="inline-flex items-center gap-1 rounded bg-emerald-600 px-3 py-1.5 text-white hover:bg-emerald-700"
                    >
                      <ThumbsUp className="h-3.5 w-3.5" /> Accept
                    </button>
                    <button
                      onClick={() => handleReview("dismissed")}
                      className="inline-flex items-center gap-1 rounded border border-slate-200 px-3 py-1.5 hover:bg-slate-50 dark:border-slate-700"
                    >
                      <ThumbsDown className="h-3.5 w-3.5" /> Dismiss
                    </button>
                    {canApprove && (selected.correction_text || selected.proposed_value) && (
                      <button
                        onClick={handleApproveCorrection}
                        className="inline-flex items-center gap-1 rounded bg-indigo-600 px-3 py-1.5 text-white hover:bg-indigo-700"
                      >
                        <CheckCircle2 className="h-3.5 w-3.5" /> Approve &amp; Apply Correction
                      </button>
                    )}
                  </div>
                </div>
              )}

              <div>
                <h3 className="font-semibold uppercase tracking-wider text-slate-500 mb-2 flex items-center gap-1">
                  <History className="h-3.5 w-3.5" /> Audit History ({selected.history.length})
                </h3>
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
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
