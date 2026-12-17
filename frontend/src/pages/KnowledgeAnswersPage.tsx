import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  Send,
  AlertTriangle,
  CheckCircle2,
  ShieldCheck,
  HelpCircle,
  FileText,
  Scale,
} from "lucide-react";
import { api, type KnowledgeAnswer } from "../lib/api";
import { useOrg } from "../contexts/OrgContext";

const SUMMARY_BADGE: Record<string, { label: string; cls: string }> = {
  verified: {
    label: "Verified Evidence",
    cls: "bg-emerald-50 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300",
  },
  disputed: {
    label: "Disputed — Conflicts Detected",
    cls: "bg-red-50 text-red-700 dark:bg-red-950 dark:text-red-300",
  },
  partial_unverified: {
    label: "Unverified / Partial Evidence",
    cls: "bg-amber-50 text-amber-700 dark:bg-amber-950 dark:text-amber-300",
  },
  insufficient_evidence: {
    label: "Insufficient Evidence",
    cls: "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300",
  },
};

export function KnowledgeAnswersPage() {
  const { activeOrg } = useOrg();
  const [question, setQuestion] = useState("");
  const [history, setHistory] = useState<KnowledgeAnswer[]>([]);
  const [activeAnswer, setActiveAnswer] = useState<KnowledgeAnswer | null>(null);
  const [asking, setAsking] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const canAsk = activeOrg && activeOrg.role !== "viewer";

  useEffect(() => {
    if (!activeOrg) return;
    setLoading(true);
    api
      .listAnswers(activeOrg.id)
      .then((list) => {
        setHistory(list);
        setActiveAnswer(list[0] ?? null);
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load answers."))
      .finally(() => setLoading(false));
  }, [activeOrg?.id]);

  const handleAsk = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeOrg || !question.trim()) return;
    setAsking(true);
    setError(null);
    try {
      const ans = await api.askQuestion(activeOrg.id, { question: question.trim() });
      setActiveAnswer(ans);
      setHistory((prev) => [ans, ...prev]);
      setQuestion("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to answer question.");
    } finally {
      setAsking(false);
    }
  };

  if (!activeOrg) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-8 text-sm text-slate-500 dark:border-slate-800 dark:bg-slate-900">
        Create or select an organization to ask questions.
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold text-slate-900 dark:text-white">
          Knowledge Answers
        </h1>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Dispute-aware Q&amp;A grounded in verified claims, source spans, and open contradiction findings.
        </p>
      </div>

      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700 dark:border-red-900/50 dark:bg-red-950/40 dark:text-red-300">
          {error}
        </div>
      )}

      {canAsk && (
        <form
          onSubmit={handleAsk}
          className="flex gap-3 rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900"
        >
          <input
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="Ask a question about company policies, decisions, or operations…"
            className="flex-1 rounded-lg border border-slate-300 px-3.5 py-2 text-sm focus:border-indigo-500 focus:outline-none dark:border-slate-700 dark:bg-slate-800"
          />
          <button
            type="submit"
            disabled={asking || !question.trim()}
            className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
          >
            <Send className="h-4 w-4" />
            {asking ? "Analyzing…" : "Ask"}
          </button>
        </form>
      )}

      <div className="grid gap-6 lg:grid-cols-12">
        {/* History */}
        <div className="lg:col-span-4 rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900 overflow-hidden">
          <div className="border-b border-slate-200 px-4 py-3 text-xs font-semibold uppercase tracking-wider text-slate-500 dark:border-slate-800">
            Recent Questions ({history.length})
          </div>
          {loading ? (
            <div className="p-6 text-sm text-slate-500">Loading history…</div>
          ) : history.length === 0 ? (
            <div className="p-8 text-center">
              <HelpCircle className="mx-auto h-8 w-8 text-slate-300 dark:text-slate-600" />
              <p className="mt-2 text-sm text-slate-500">No questions asked yet.</p>
            </div>
          ) : (
            <div className="divide-y divide-slate-100 dark:divide-slate-800 max-h-[600px] overflow-y-auto">
              {history.map((item) => (
                <button
                  key={item.answer_id}
                  onClick={() => setActiveAnswer(item)}
                  className={`w-full text-left px-4 py-3 ${
                    activeAnswer?.answer_id === item.answer_id
                      ? "bg-indigo-50/70 dark:bg-indigo-950/40"
                      : "hover:bg-slate-50 dark:hover:bg-slate-800/40"
                  }`}
                >
                  <p className="text-sm font-medium text-slate-900 dark:text-white line-clamp-2">
                    {item.question_text}
                  </p>
                  <div className="mt-1 flex items-center gap-2 text-[11px] text-slate-500">
                    <span>{Math.round(item.confidence * 100)}% conf</span>
                    {item.has_disputes && (
                      <span className="text-red-600 font-medium">· Disputed</span>
                    )}
                    {item.insufficient_evidence && <span>· Insufficient</span>}
                  </div>
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Active Answer */}
        <div className="lg:col-span-8 rounded-xl border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
          {!activeAnswer ? (
            <div className="py-12 text-center text-sm text-slate-500">
              Ask a question or select a previous answer to inspect citations and disputes.
            </div>
          ) : (
            <div className="space-y-6">
              <div className="flex flex-wrap items-start justify-between gap-2 border-b border-slate-200 pb-4 dark:border-slate-800">
                <div>
                  <h2 className="text-lg font-semibold text-slate-900 dark:text-white">
                    {activeAnswer.question_text}
                  </h2>
                  <p className="mt-1 text-xs text-slate-400">
                    As of {new Date(activeAnswer.as_of).toLocaleString()} · Confidence:{" "}
                    {Math.round(activeAnswer.confidence * 100)}%
                  </p>
                </div>
                <span
                  className={`rounded-full px-3 py-1 text-xs font-semibold ${
                    (SUMMARY_BADGE[activeAnswer.evidence_summary] || SUMMARY_BADGE.verified).cls
                  }`}
                >
                  {(SUMMARY_BADGE[activeAnswer.evidence_summary] || SUMMARY_BADGE.verified).label}
                </span>
              </div>

              {activeAnswer.has_disputes && (
                <div className="rounded-xl border border-red-200 bg-red-50/70 p-4 dark:border-red-900/50 dark:bg-red-950/30">
                  <div className="flex items-center gap-2 text-sm font-semibold text-red-800 dark:text-red-300">
                    <AlertTriangle className="h-4 w-4" />
                    Unresolved Contradictions Detected
                  </div>
                  <p className="mt-1 text-xs text-red-700 dark:text-red-300">
                    Z-Brain does not silently choose one side of an active dispute. Review both positions in{" "}
                    <Link to="/contradictions" className="underline font-medium">
                      Contradiction Court
                    </Link>
                    .
                  </p>
                  {activeAnswer.contradictions.map((x) => (
                    <div
                      key={x.id}
                      className="mt-2 rounded-lg bg-white/80 p-3 text-xs dark:bg-slate-900/80"
                    >
                      <div className="font-semibold flex items-center gap-1.5">
                        <Scale className="h-3.5 w-3.5 text-red-600" />
                        {x.claim_a_key} vs {x.claim_b_key} ({x.contradiction_type})
                      </div>
                      <p className="mt-1 text-slate-600 dark:text-slate-300">{x.description}</p>
                    </div>
                  ))}
                </div>
              )}

              <div className="whitespace-pre-wrap text-sm leading-relaxed text-slate-800 dark:text-slate-200">
                {activeAnswer.answer_text}
              </div>

              <div>
                <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-3">
                  Citations &amp; Evidence ({activeAnswer.citations.length})
                </h3>
                {activeAnswer.citations.length === 0 ? (
                  <p className="text-xs text-slate-500">
                    No supporting claims were found for this query.
                  </p>
                ) : (
                  <div className="space-y-2.5">
                    {activeAnswer.citations.map((cit) => (
                      <div
                        key={cit.claim_version_id}
                        className="rounded-lg border border-slate-200 p-3 text-xs dark:border-slate-800"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2">
                            <span className="font-mono font-semibold text-indigo-600 dark:text-indigo-400">
                              [{cit.claim_key}]
                            </span>
                            <span className="rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium uppercase dark:bg-slate-800">
                              {cit.evidence_status}
                            </span>
                            {cit.is_disputed && (
                              <span className="rounded bg-red-50 px-1.5 py-0.5 text-[10px] font-semibold text-red-700 dark:bg-red-950 dark:text-red-300">
                                DISPUTED
                              </span>
                            )}
                          </div>
                          {cit.integrity_ok ? (
                            <span className="inline-flex items-center gap-1 text-emerald-600">
                              <ShieldCheck className="h-3.5 w-3.5" /> Verified
                            </span>
                          ) : (
                            <span className="inline-flex items-center gap-1 text-slate-400">
                              <CheckCircle2 className="h-3.5 w-3.5" /> {Math.round(cit.confidence * 100)}%
                            </span>
                          )}
                        </div>
                        <p className="mt-1.5 font-medium text-slate-800 dark:text-slate-200">
                          {cit.statement}
                        </p>
                        {cit.excerpt && (
                          <p className="mt-1 border-l-2 border-indigo-300 pl-2 italic text-slate-500">
                            <FileText className="inline h-3 w-3 mr-1" />
                            {cit.document_title} ({cit.locator}): &ldquo;{cit.excerpt}&rdquo;
                          </p>
                        )}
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
