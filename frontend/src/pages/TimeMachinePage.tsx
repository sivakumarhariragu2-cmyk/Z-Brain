import React, { useEffect, useState } from "react";
import {
  History,
  GitCompare,
  Send,
  FileText,
  Clock,
  AlertCircle,
} from "lucide-react";
import {
  api,
  type KnowledgeAnswer,
  type TimeMachineCompare,
  type TimeMachineSnapshot,
} from "../lib/api";
import { useOrg } from "../contexts/OrgContext";

function toLocalDateTimeInput(d: Date): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export function TimeMachinePage() {
  const { activeOrg } = useOrg();
  const [asOfInput, setAsOfInput] = useState(() => toLocalDateTimeInput(new Date()));
  const [fromInput, setFromInput] = useState(() =>
    toLocalDateTimeInput(new Date(Date.now() - 7 * 24 * 3600 * 1000))
  );
  const [toInput, setToInput] = useState(() => toLocalDateTimeInput(new Date()));

  const [tab, setTab] = useState<"snapshot" | "compare" | "ask">("snapshot");
  const [snapshot, setSnapshot] = useState<TimeMachineSnapshot | null>(null);
  const [compare, setCompare] = useState<TimeMachineCompare | null>(null);
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState<KnowledgeAnswer | null>(null);

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const canAsk = activeOrg && activeOrg.role !== "viewer";

  const loadSnapshot = async () => {
    if (!activeOrg) return;
    setLoading(true);
    setError(null);
    try {
      const iso = new Date(asOfInput).toISOString();
      setSnapshot(await api.getTimeMachineSnapshot(activeOrg.id, iso));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load historical snapshot.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadSnapshot();
  }, [activeOrg?.id]);

  const handleCompare = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeOrg) return;
    setLoading(true);
    setError(null);
    try {
      setCompare(
        await api.compareTimeMachine(
          activeOrg.id,
          new Date(fromInput).toISOString(),
          new Date(toInput).toISOString()
        )
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Comparison failed.");
    } finally {
      setLoading(false);
    }
  };

  const handleAsk = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeOrg || !question.trim()) return;
    setLoading(true);
    setError(null);
    try {
      setAnswer(
        await api.askTimeMachine(activeOrg.id, {
          question: question.trim(),
          as_of: new Date(asOfInput).toISOString(),
        })
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Historical query failed.");
    } finally {
      setLoading(false);
    }
  };

  if (!activeOrg) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-8 text-sm text-slate-500 dark:border-slate-800 dark:bg-slate-900">
        Create or select an organization to use Time Machine.
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold text-slate-900 dark:text-white">
          Time Machine
        </h1>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Inspect historical knowledge snapshots, distinguish effective/upload/discovery dates, and compare policy evolution.
        </p>
      </div>

      {error && (
        <div className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700 dark:border-red-900/50 dark:bg-red-950/40 dark:text-red-300">
          <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
          <span>{error}</span>
        </div>
      )}

      {/* As-Of Selector & Tabs */}
      <div className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900 flex flex-wrap items-center justify-between gap-4">
        <div className="flex flex-wrap items-center gap-3">
          <label className="text-xs font-semibold uppercase tracking-wider text-slate-500 flex items-center gap-1.5">
            <Clock className="h-4 w-4" /> As Of:
          </label>
          <input
            type="datetime-local"
            value={asOfInput}
            onChange={(e) => setAsOfInput(e.target.value)}
            className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm dark:border-slate-700 dark:bg-slate-800"
          />
          <button
            onClick={loadSnapshot}
            disabled={loading}
            className="rounded-lg bg-indigo-600 px-3.5 py-1.5 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
          >
            Load Snapshot
          </button>
        </div>

        <div className="flex gap-2 text-xs">
          {[
            { id: "snapshot", label: "Snapshot" },
            { id: "compare", label: "Compare Dates" },
            { id: "ask", label: "Historical Q&A" },
          ].map((t) => (
            <button
              key={t.id}
              onClick={() => setTab(t.id as "snapshot" | "compare" | "ask")}
              className={`rounded-lg px-3 py-1.5 font-medium ${
                tab === t.id
                  ? "bg-indigo-50 text-indigo-700 dark:bg-indigo-950 dark:text-indigo-300"
                  : "text-slate-600 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-slate-800"
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>
      </div>

      {tab === "snapshot" && (
        <div className="space-y-4">
          {snapshot && (
            <div className="grid gap-3 sm:grid-cols-3">
              <div className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
                <p className="text-xs text-slate-500">Claims Known As Of Date</p>
                <p className="mt-1 text-2xl font-semibold">{snapshot.claim_count}</p>
              </div>
              <div className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
                <p className="text-xs text-slate-500">Active Documents</p>
                <p className="mt-1 text-2xl font-semibold">{snapshot.document_count}</p>
              </div>
              <div className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
                <p className="text-xs text-slate-500">Changed After Date</p>
                <p className="mt-1 text-2xl font-semibold text-amber-600">
                  {snapshot.changed_after_count}
                </p>
              </div>
            </div>
          )}

          <div className="rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900 overflow-hidden">
            {!snapshot || snapshot.claims.length === 0 ? (
              <div className="p-8 text-center">
                <History className="mx-auto h-8 w-8 text-slate-300 dark:text-slate-600" />
                <p className="mt-2 text-sm text-slate-500">
                  No claims recorded as of {new Date(asOfInput).toLocaleString()}.
                </p>
              </div>
            ) : (
              <div className="divide-y divide-slate-100 dark:divide-slate-800">
                {snapshot.claims.map((c) => (
                  <div key={c.claim_version_id} className="p-4 space-y-1.5">
                    <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                      <div className="flex items-center gap-2">
                        <span className="font-mono font-semibold text-indigo-600">
                          {c.claim_key} (v{c.version_number})
                        </span>
                        <span className="rounded bg-slate-100 px-2 py-0.5 text-[10px] font-semibold uppercase dark:bg-slate-800">
                          {c.historical_status}
                        </span>
                        {c.changed_after_as_of && (
                          <span className="rounded bg-amber-50 px-2 py-0.5 text-[10px] font-medium text-amber-700 dark:bg-amber-950 dark:text-amber-300">
                            Updated later
                          </span>
                        )}
                      </div>
                      {c.document_title && (
                        <span className="text-slate-500 inline-flex items-center gap-1">
                          <FileText className="h-3 w-3" /> {c.document_title}
                        </span>
                      )}
                    </div>
                    <p className="text-sm text-slate-900 dark:text-white">{c.statement}</p>
                    <div className="flex flex-wrap gap-4 text-[11px] text-slate-400">
                      <span>Effective: {c.effective_date || "—"}</span>
                      <span>
                        Uploaded: {c.uploaded_at ? new Date(c.uploaded_at).toLocaleDateString() : "—"}
                      </span>
                      <span>Discovered: {new Date(c.discovered_at).toLocaleDateString()}</span>
                      <span>Version: {new Date(c.version_created_at).toLocaleDateString()}</span>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {tab === "compare" && (
        <div className="space-y-4">
          <form
            onSubmit={handleCompare}
            className="flex flex-wrap items-center gap-3 rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900"
          >
            <input
              type="datetime-local"
              value={fromInput}
              onChange={(e) => setFromInput(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm dark:border-slate-700 dark:bg-slate-800"
            />
            <span className="text-xs text-slate-400">→</span>
            <input
              type="datetime-local"
              value={toInput}
              onChange={(e) => setToInput(e.target.value)}
              className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm dark:border-slate-700 dark:bg-slate-800"
            />
            <button
              type="submit"
              disabled={loading}
              className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-1.5 text-sm font-medium text-white hover:bg-indigo-700"
            >
              <GitCompare className="h-4 w-4" /> Compare
            </button>
          </form>

          {compare && (
            <div className="grid gap-4 md:grid-cols-3 text-xs">
              {[
                { title: "Added Claims", items: compare.added_claims },
                { title: "Modified Claims", items: compare.modified_claims },
                { title: "Retired / Expired", items: compare.retired_or_expired_claims },
              ].map((col) => (
                <div
                  key={col.title}
                  className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900 space-y-2"
                >
                  <h3 className="font-semibold uppercase tracking-wider text-slate-500">
                    {col.title} ({col.items.length})
                  </h3>
                  {col.items.length === 0 ? (
                    <p className="text-slate-400">None</p>
                  ) : (
                    col.items.map((d) => (
                      <div key={d.claim_id} className="rounded bg-slate-50 p-2.5 dark:bg-slate-800/60">
                        <span className="font-mono font-semibold text-indigo-600">{d.claim_key}</span>
                        {d.from_statement && (
                          <p className="mt-1 text-slate-400 line-through">{d.from_statement}</p>
                        )}
                        {d.to_statement && (
                          <p className="mt-1 text-slate-800 dark:text-slate-200">{d.to_statement}</p>
                        )}
                      </div>
                    ))
                  )}
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {tab === "ask" && (
        <div className="space-y-4">
          {canAsk && (
            <form
              onSubmit={handleAsk}
              className="flex gap-3 rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900"
            >
              <input
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
                placeholder={`Ask what was known as of ${new Date(asOfInput).toLocaleDateString()}…`}
                className="flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-800"
              />
              <button
                type="submit"
                disabled={loading || !question.trim()}
                className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
              >
                <Send className="h-4 w-4" /> Ask As-Of
              </button>
            </form>
          )}

          {answer && (
            <div className="rounded-xl border border-slate-200 bg-white p-6 space-y-4 dark:border-slate-800 dark:bg-slate-900">
              <div className="flex justify-between text-xs text-slate-400">
                <span>As of {new Date(answer.as_of).toLocaleString()}</span>
                <span>Confidence: {Math.round(answer.confidence * 100)}%</span>
              </div>
              <div className="whitespace-pre-wrap text-sm text-slate-800 dark:text-slate-200">
                {answer.answer_text}
              </div>
              {answer.citations.length > 0 && (
                <div className="space-y-1.5 text-xs">
                  <p className="font-semibold text-slate-500 uppercase">Historical Citations</p>
                  {answer.citations.map((c) => (
                    <div key={c.claim_version_id} className="rounded bg-slate-50 p-2 dark:bg-slate-800/60">
                      <span className="font-mono font-semibold">[{c.claim_key}]</span> {c.statement}
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
