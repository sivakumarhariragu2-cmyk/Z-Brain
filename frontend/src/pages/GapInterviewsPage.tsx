import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  CheckCircle2,
  MessageSquarePlus,
  Play,
  Plus,
  RefreshCw,
  Search,
  Sparkles,
  AlertTriangle,
} from "lucide-react";
import {
  api,
  type DebtSeverity,
  type GapCategory,
  type GapInterviewMetrics,
  type InterviewDetail,
  type InterviewType,
  type KnowledgeGap,
  type OrgMember,
} from "../lib/api";
import { useOrg } from "../contexts/OrgContext";

const GAP_CAT_LABELS: Record<GapCategory, string> = {
  missing_process: "Missing Process",
  missing_decision: "Missing Decision",
  missing_policy: "Missing Policy",
  missing_ownership: "Missing Ownership",
  missing_operational: "Missing Operational",
  contradiction_gap: "Contradiction Gap",
};

export function GapInterviewsPage() {
  const { activeOrg } = useOrg();
  const [metrics, setMetrics] = useState<GapInterviewMetrics | null>(null);
  const [gaps, setGaps] = useState<KnowledgeGap[]>([]);
  const [interviews, setInterviews] = useState<InterviewDetail[]>([]);
  const [members, setMembers] = useState<OrgMember[]>([]);
  const [selectedInterviewId, setSelectedInterviewId] = useState<string | null>(null);

  const [gapSearch, setGapSearch] = useState("");
  const [gapCatFilter, setGapCatFilter] = useState("");
  const [gapSevFilter, setGapSevFilter] = useState("");

  const [showCreate, setShowCreate] = useState(false);
  const [newGapId, setNewGapId] = useState("");
  const [newTitle, setNewTitle] = useState("");
  const [newDesc, setNewDesc] = useState("");
  const [newType, setNewType] = useState<InterviewType>("process_discovery");
  const [newPrio, setNewPrio] = useState<DebtSeverity>("medium");
  const [newInterviewee, setNewInterviewee] = useState("");

  const [manualQuestion, setManualQuestion] = useState("");
  const [draftAnswers, setDraftAnswers] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const canEdit =
    activeOrg?.role === "owner" || activeOrg?.role === "admin" || activeOrg?.role === "editor";

  const loadAll = async () => {
    if (!activeOrg) return;
    setLoading(true);
    setError(null);
    try {
      const [m, gRes, ivList] = await Promise.all([
        api.getGapInterviewMetrics(activeOrg.id),
        api.listGaps(activeOrg.id, {
          category: gapCatFilter || undefined,
          severity: gapSevFilter || undefined,
          search: gapSearch || undefined,
        }),
        api.listInterviews(activeOrg.id),
      ]);
      setMetrics(m);
      setGaps(gRes.items);
      setInterviews(ivList);
      if (ivList.length > 0 && !ivList.some((i) => i.id === selectedInterviewId)) {
        setSelectedInterviewId(ivList[0].id);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load Gap Interviews.");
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
  }, [activeOrg?.id, gapCatFilter, gapSevFilter]);

  const selected = interviews.find((i) => i.id === selectedInterviewId) ?? null;

  const handleRefreshGaps = async () => {
    if (!activeOrg) return;
    setBusy(true);
    setError(null);
    try {
      await api.refreshGaps(activeOrg.id);
      setNotice("Knowledge gaps refreshed from organization records.");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to refresh gaps.");
    } finally {
      setBusy(false);
    }
  };

  const handleCreateInterview = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeOrg || !newTitle.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const created = await api.createInterview(activeOrg.id, {
        gap_id: newGapId || undefined,
        title: newTitle.trim(),
        description: newDesc || undefined,
        interview_type: newType,
        priority: newPrio,
        interviewee_id: newInterviewee || undefined,
      });
      setShowCreate(false);
      setNewTitle("");
      setNewDesc("");
      setSelectedInterviewId(created.id);
      setNotice("Gap interview created.");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create interview.");
    } finally {
      setBusy(false);
    }
  };

  const handleGenerateQuestions = async () => {
    if (!activeOrg || !selected) return;
    setBusy(true);
    setError(null);
    try {
      await api.generateInterviewQuestions(activeOrg.id, selected.id);
      setNotice("Contextual interview questions generated via Gemini.");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "AI question generation failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleAddManualQuestion = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeOrg || !selected || !manualQuestion.trim()) return;
    setBusy(true);
    setError(null);
    try {
      await api.addInterviewQuestion(activeOrg.id, selected.id, manualQuestion.trim());
      setManualQuestion("");
      setNotice("Question added.");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to add question.");
    } finally {
      setBusy(false);
    }
  };

  const handleSaveResponse = async (questionId: string) => {
    if (!activeOrg || !draftAnswers[questionId]?.trim()) return;
    setBusy(true);
    setError(null);
    try {
      await api.saveInterviewResponse(activeOrg.id, questionId, {
        answer_text: draftAnswers[questionId].trim(),
        question_status: "answered",
      });
      setDraftAnswers((prev) => ({ ...prev, [questionId]: "" }));
      setNotice("Response saved with immutable history.");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save response.");
    } finally {
      setBusy(false);
    }
  };

  const handleExtractClaims = async () => {
    if (!activeOrg || !selected) return;
    setBusy(true);
    setError(null);
    try {
      await api.extractInterviewClaims(activeOrg.id, selected.id);
      setNotice("Candidate claims extracted for human review.");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Claim extraction failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleApproveCandidate = async (candidateId: string) => {
    if (!activeOrg || !selected) return;
    setBusy(true);
    setError(null);
    try {
      await api.approveInterviewCandidate(activeOrg.id, selected.id, candidateId);
      setNotice("Candidate claim submitted to Claim Ledger as 'proposed' with interview transcript evidence.");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to submit candidate claim.");
    } finally {
      setBusy(false);
    }
  };

  const handleResolveGap = async (gapId: string) => {
    if (!activeOrg) return;
    setBusy(true);
    setError(null);
    try {
      await api.resolveGap(activeOrg.id, gapId);
      setNotice("Knowledge gap verified and marked resolved.");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not resolve gap.");
    } finally {
      setBusy(false);
    }
  };

  if (!activeOrg) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-8 text-sm text-slate-500 dark:border-slate-800 dark:bg-slate-900">
        Create or select an organization to run Gap Interviews.
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900 dark:text-white">
            Gap Interviews
          </h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Identify missing organizational knowledge, run AI-guided interviews, and capture traceable proposed claims.
          </p>
        </div>
        {canEdit && (
          <div className="flex gap-2">
            <button
              onClick={handleRefreshGaps}
              disabled={busy}
              className="inline-flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-3.5 py-2 text-sm font-medium hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-900"
            >
              <RefreshCw className={`h-4 w-4 ${busy ? "animate-spin" : ""}`} /> Refresh Gaps
            </button>
            <button
              onClick={() => setShowCreate((s) => !s)}
              className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700"
            >
              <Plus className="h-4 w-4" /> New Interview
            </button>
          </div>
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

      {/* Metrics Dashboard */}
      {metrics && (
        <div className="grid gap-3 grid-cols-2 sm:grid-cols-6">
          <div className="rounded-xl border border-slate-200 bg-white p-3.5 dark:border-slate-800 dark:bg-slate-900">
            <p className="text-xs text-slate-500">Total Gaps</p>
            <p className="mt-1 text-xl font-bold">{metrics.total_gaps}</p>
          </div>
          <div className="rounded-xl border border-slate-200 bg-white p-3.5 dark:border-slate-800 dark:bg-slate-900">
            <p className="text-xs text-slate-500">Open / Resolved</p>
            <p className="mt-1 text-xl font-bold">
              {metrics.open_gaps} / <span className="text-emerald-600">{metrics.resolved_gaps}</span>
            </p>
          </div>
          <div className="rounded-xl border border-slate-200 bg-white p-3.5 dark:border-slate-800 dark:bg-slate-900">
            <p className="text-xs text-slate-500">Critical &amp; High</p>
            <p className="mt-1 text-xl font-bold text-red-600">{metrics.critical_high_gaps}</p>
          </div>
          <div className="rounded-xl border border-slate-200 bg-white p-3.5 dark:border-slate-800 dark:bg-slate-900">
            <p className="text-xs text-slate-500">Interviews</p>
            <p className="mt-1 text-xl font-bold">
              {metrics.completed_interviews}/{metrics.total_interviews} done
            </p>
          </div>
          <div className="rounded-xl border border-slate-200 bg-white p-3.5 dark:border-slate-800 dark:bg-slate-900">
            <p className="text-xs text-slate-500">Questions Answered</p>
            <p className="mt-1 text-xl font-bold">{metrics.questions_answered}</p>
          </div>
          <div className="rounded-xl border border-slate-200 bg-white p-3.5 dark:border-slate-800 dark:bg-slate-900">
            <p className="text-xs text-slate-500">Claims Captured</p>
            <p className="mt-1 text-xl font-bold text-indigo-600">
              {metrics.claims_approved}/{metrics.claims_extracted}
            </p>
          </div>
        </div>
      )}

      {/* Create Interview Form */}
      {showCreate && canEdit && (
        <form
          onSubmit={handleCreateInterview}
          className="rounded-xl border border-slate-200 bg-white p-5 space-y-3 text-sm dark:border-slate-800 dark:bg-slate-900"
        >
          <div className="grid gap-3 sm:grid-cols-3">
            <input
              required
              value={newTitle}
              onChange={(e) => setNewTitle(e.target.value)}
              placeholder="Interview title…"
              className="rounded-lg border border-slate-300 px-3 py-2 dark:border-slate-700 dark:bg-slate-800"
            />
            <select
              value={newGapId}
              onChange={(e) => setNewGapId(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 dark:border-slate-700 dark:bg-slate-800"
            >
              <option value="">Optional linked gap…</option>
              {gaps.map((g) => (
                <option key={g.id} value={g.id}>
                  [{g.severity}] {g.title.slice(0, 60)}
                </option>
              ))}
            </select>
            <select
              value={newType}
              onChange={(e) => setNewType(e.target.value as InterviewType)}
              className="rounded-lg border border-slate-300 px-3 py-2 dark:border-slate-700 dark:bg-slate-800"
            >
              <option value="process_discovery">Process Discovery</option>
              <option value="policy_clarification">Policy Clarification</option>
              <option value="decision_explanation">Decision Explanation</option>
              <option value="operational_capture">Operational Capture</option>
              <option value="ownership_clarification">Ownership Clarification</option>
              <option value="contradiction_resolution">Contradiction Resolution</option>
            </select>
          </div>
          <div className="grid gap-3 sm:grid-cols-3">
            <input
              value={newDesc}
              onChange={(e) => setNewDesc(e.target.value)}
              placeholder="Interview objective / notes…"
              className="sm:col-span-2 rounded-lg border border-slate-300 px-3 py-2 dark:border-slate-700 dark:bg-slate-800"
            />
            <select
              value={newInterviewee}
              onChange={(e) => setNewInterviewee(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-2 dark:border-slate-700 dark:bg-slate-800"
            >
              <option value="">Assign participant…</option>
              {members.map((m) => (
                <option key={m.user_id} value={m.user_id}>
                  {m.full_name || m.email} ({m.role})
                </option>
              ))}
            </select>
          </div>
          <div className="flex gap-2">
            <select
              value={newPrio}
              onChange={(e) => setNewPrio(e.target.value as DebtSeverity)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-xs dark:border-slate-700 dark:bg-slate-800"
            >
              <option value="critical">critical</option>
              <option value="high">high</option>
              <option value="medium">medium</option>
              <option value="low">low</option>
            </select>
            <button
              type="submit"
              disabled={busy}
              className="rounded-lg bg-indigo-600 px-4 py-2 text-xs font-medium text-white hover:bg-indigo-700"
            >
              Create Interview
            </button>
          </div>
        </form>
      )}

      {/* Gap Explorer */}
      <div className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold">Identified Knowledge Gaps ({gaps.length})</h2>
          <div className="flex flex-wrap gap-2">
            <div className="relative">
              <Search className="absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-400" />
              <input
                value={gapSearch}
                onChange={(e) => setGapSearch(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && loadAll()}
                placeholder="Search gaps…"
                className="rounded border border-slate-200 pl-8 pr-2.5 py-1 text-xs dark:border-slate-700 dark:bg-slate-800"
              />
            </div>
            <select
              value={gapCatFilter}
              onChange={(e) => setGapCatFilter(e.target.value)}
              className="rounded border border-slate-200 px-2 py-1 text-xs dark:border-slate-700 dark:bg-slate-800"
            >
              <option value="">All categories</option>
              {Object.entries(GAP_CAT_LABELS).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
            <select
              value={gapSevFilter}
              onChange={(e) => setGapSevFilter(e.target.value)}
              className="rounded border border-slate-200 px-2 py-1 text-xs dark:border-slate-700 dark:bg-slate-800"
            >
              <option value="">All severities</option>
              <option value="critical">critical</option>
              <option value="high">high</option>
              <option value="medium">medium</option>
              <option value="low">low</option>
            </select>
          </div>
        </div>

        {gaps.length === 0 ? (
          <p className="text-xs text-slate-500 py-2">
            No knowledge gaps recorded yet. Click &ldquo;Refresh Gaps&rdquo; to analyze your organization&apos;s knowledge base.
          </p>
        ) : (
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {gaps.slice(0, 9).map((g) => (
              <div key={g.id} className="rounded-lg border border-slate-100 p-3 text-xs dark:border-slate-800 space-y-1.5">
                <div className="flex justify-between items-center">
                  <span className="font-semibold text-indigo-600 uppercase text-[10px]">
                    {GAP_CAT_LABELS[g.category]} · P{g.priority_score}
                  </span>
                  <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] uppercase dark:bg-slate-800">
                    {g.status}
                  </span>
                </div>
                <p className="font-medium text-slate-900 dark:text-white line-clamp-2">{g.title}</p>
                <p className="text-[11px] text-slate-500">
                  {g.interview_count} interview(s) · {g.approved_claims_count} claim(s) captured
                </p>
                {canEdit && g.status !== "resolved" && (
                  <div className="flex gap-2 pt-1">
                    <button
                      onClick={() => {
                        setNewGapId(g.id);
                        setNewTitle(`Interview: ${g.title.slice(0, 120)}`);
                        setShowCreate(true);
                      }}
                      className="text-[11px] text-indigo-600 hover:underline"
                    >
                      + Start Interview
                    </button>
                    <button
                      onClick={() => handleResolveGap(g.id)}
                      className="text-[11px] text-emerald-600 hover:underline"
                    >
                      Verify &amp; Resolve
                    </button>
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Interview List + Interactive Workspace */}
      <div className="grid gap-6 lg:grid-cols-12">
        <div className="lg:col-span-4 rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900 overflow-hidden">
          <div className="border-b border-slate-100 px-4 py-2.5 text-xs font-semibold text-slate-500 dark:border-slate-800">
            Interviews ({interviews.length})
          </div>
          {loading ? (
            <div className="p-6 text-sm text-slate-500">Loading interviews…</div>
          ) : interviews.length === 0 ? (
            <div className="p-8 text-center text-xs text-slate-500">
              No interviews created yet.
            </div>
          ) : (
            <div className="divide-y divide-slate-100 dark:divide-slate-800">
              {interviews.map((iv) => (
                <button
                  key={iv.id}
                  onClick={() => setSelectedInterviewId(iv.id)}
                  className={`w-full text-left px-4 py-3 ${
                    selectedInterviewId === iv.id
                      ? "bg-indigo-50/70 dark:bg-indigo-950/40"
                      : "hover:bg-slate-50 dark:hover:bg-slate-800/40"
                  }`}
                >
                  <div className="flex justify-between text-[10px] uppercase font-semibold">
                    <span className="text-indigo-600">{iv.interview_type.replace("_", " ")}</span>
                    <span className="rounded bg-slate-100 px-1.5 py-0.5 dark:bg-slate-800">
                      {iv.status}
                    </span>
                  </div>
                  <p className="mt-1 text-xs font-medium text-slate-900 dark:text-white line-clamp-1">
                    {iv.title}
                  </p>
                  <p className="mt-0.5 text-[11px] text-slate-500">
                    {iv.questions.length} question(s) · {iv.candidates.length} extracted claim(s)
                  </p>
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="lg:col-span-8 rounded-xl border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
          {!selected ? (
            <div className="py-12 text-center text-sm text-slate-500">
              Select an interview to manage questions, record responses, and extract claims.
            </div>
          ) : (
            <div className="space-y-5 text-xs">
              <div className="flex flex-wrap justify-between items-start gap-2 border-b border-slate-200 pb-3 dark:border-slate-800">
                <div>
                  <h2 className="text-base font-semibold text-slate-900 dark:text-white">
                    {selected.title}
                  </h2>
                  {selected.gap_title && (
                    <p className="text-slate-500 mt-0.5">Linked Gap: {selected.gap_title}</p>
                  )}
                </div>
                {canEdit && (
                  <div className="flex flex-wrap gap-2">
                    {(selected.status === "draft" || selected.status === "scheduled") && (
                      <button
                        onClick={() => api.updateInterview(activeOrg.id, selected.id, { status: "in_progress" }).then(loadAll)}
                        className="inline-flex items-center gap-1 rounded bg-indigo-600 px-3 py-1.5 text-white hover:bg-indigo-700"
                      >
                        <Play className="h-3.5 w-3.5" /> Start
                      </button>
                    )}
                    {selected.status === "in_progress" && (
                      <button
                        onClick={() => api.updateInterview(activeOrg.id, selected.id, { status: "completed" }).then(loadAll)}
                        className="inline-flex items-center gap-1 rounded bg-emerald-600 px-3 py-1.5 text-white hover:bg-emerald-700"
                      >
                        <CheckCircle2 className="h-3.5 w-3.5" /> Complete
                      </button>
                    )}
                    {selected.status !== "completed" && selected.status !== "cancelled" && (
                      <>
                        <button
                          onClick={handleGenerateQuestions}
                          disabled={busy}
                          className="inline-flex items-center gap-1 rounded border border-indigo-200 px-3 py-1.5 text-indigo-700 hover:bg-indigo-50 dark:border-indigo-900 dark:text-indigo-300"
                        >
                          <Sparkles className="h-3.5 w-3.5" /> AI Questions
                        </button>
                        <button
                          onClick={handleExtractClaims}
                          disabled={busy}
                          className="inline-flex items-center gap-1 rounded border border-slate-200 px-3 py-1.5 hover:bg-slate-50 dark:border-slate-700"
                        >
                          Extract Claims
                        </button>
                      </>
                    )}
                    {selected.status === "completed" && (
                      <button
                        onClick={handleExtractClaims}
                        disabled={busy}
                        className="inline-flex items-center gap-1 rounded bg-indigo-600 px-3 py-1.5 text-white hover:bg-indigo-700"
                      >
                        <Sparkles className="h-3.5 w-3.5" /> Extract Candidate Claims
                      </button>
                    )}
                  </div>
                )}
              </div>

              {/* Manual Question */}
              {canEdit && selected.status !== "completed" && selected.status !== "cancelled" && (
                <form onSubmit={handleAddManualQuestion} className="flex gap-2">
                  <input
                    value={manualQuestion}
                    onChange={(e) => setManualQuestion(e.target.value)}
                    placeholder="Add manual interview question…"
                    className="flex-1 rounded border border-slate-300 px-3 py-1.5 dark:border-slate-700 dark:bg-slate-800"
                  />
                  <button
                    type="submit"
                    disabled={busy || !manualQuestion.trim()}
                    className="inline-flex items-center gap-1 rounded border border-slate-200 px-3 py-1.5 font-medium hover:bg-slate-50 dark:border-slate-700"
                  >
                    <MessageSquarePlus className="h-3.5 w-3.5" /> Add
                  </button>
                </form>
              )}

              {/* Questions & Responses */}
              <div className="space-y-3">
                {selected.questions.map((q, idx) => (
                  <div key={q.id} className="rounded-lg border border-slate-200 p-3.5 space-y-2 dark:border-slate-800">
                    <div className="flex justify-between items-start gap-2">
                      <p className="font-medium text-slate-900 dark:text-white">
                        Q{idx + 1}. {q.prompt}
                      </p>
                      <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] uppercase dark:bg-slate-800">
                        {q.is_ai_generated ? "AI · " : ""}{q.status}
                      </span>
                    </div>
                    {q.responses.map((r) => (
                      <div key={r.id} className="rounded bg-slate-50 p-2.5 text-slate-700 dark:bg-slate-800/60 dark:text-slate-300">
                        <p>{r.answer_text}</p>
                        <p className="mt-1 text-[10px] text-slate-400">
                          {r.responder_email || "user"} · {new Date(r.created_at).toLocaleString()}
                          {r.captured_claim_id && " · Linked to Claim Ledger"}
                        </p>
                      </div>
                    ))}
                    {canEdit && selected.status !== "cancelled" && (
                      <div className="flex gap-2 pt-1">
                        <input
                          value={draftAnswers[q.id] || ""}
                          onChange={(e) => setDraftAnswers((p) => ({ ...p, [q.id]: e.target.value }))}
                          placeholder="Record participant response…"
                          className="flex-1 rounded border border-slate-300 px-2.5 py-1.5 dark:border-slate-700 dark:bg-slate-800"
                        />
                        <button
                          onClick={() => handleSaveResponse(q.id)}
                          disabled={busy || !draftAnswers[q.id]?.trim()}
                          className="rounded bg-indigo-600 px-3 py-1.5 text-white hover:bg-indigo-700"
                        >
                          Save
                        </button>
                      </div>
                    )}
                  </div>
                ))}
              </div>

              {/* Extracted Candidate Claims */}
              {selected.candidates.length > 0 && (
                <div className="space-y-2 border-t border-slate-200 pt-4 dark:border-slate-800">
                  <div className="flex justify-between items-center">
                    <h3 className="font-semibold uppercase tracking-wider text-slate-500">
                      Extracted Candidate Claims ({selected.candidates.length})
                    </h3>
                    <Link to="/claims" className="text-indigo-600 hover:underline">
                      Open Claim Ledger →
                    </Link>
                  </div>
                  {selected.candidates.map((c) => (
                    <div key={c.candidate_id} className="rounded-lg border border-amber-200 bg-amber-50/40 p-3 space-y-1.5 dark:border-amber-900 dark:bg-amber-950/20">
                      <p className="font-medium text-slate-900 dark:text-white">{c.statement}</p>
                      <p className="text-[11px] text-slate-500">
                        Source Excerpt: &ldquo;{c.source_excerpt}&rdquo;
                      </p>
                      {(c.duplicate_warning || c.contradiction_warning) && (
                        <p className="flex items-center gap-1 text-[11px] text-red-600">
                          <AlertTriangle className="h-3.5 w-3.5" />
                          {c.contradiction_warning || c.duplicate_warning}
                        </p>
                      )}
                      <div className="flex justify-between items-center pt-1">
                        <span className="text-[10px] uppercase font-semibold text-slate-500">
                          Status: {c.status}
                        </span>
                        {canEdit && c.status !== "submitted_to_ledger" && (
                          <button
                            onClick={() => handleApproveCandidate(c.candidate_id)}
                            disabled={busy}
                            className="rounded bg-emerald-600 px-3 py-1 text-white hover:bg-emerald-700"
                          >
                            Submit as Proposed Claim
                          </button>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
