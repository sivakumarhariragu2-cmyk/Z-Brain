import { useEffect, useState } from "react";
import {
  ShieldCheck,
  ShieldAlert,
  RefreshCw,
  AlertTriangle,
  History,
} from "lucide-react";
import {
  api,
  type EvidenceIntegrityReport,
  type IntegrityStatus,
} from "../lib/api";
import { useOrg } from "../contexts/OrgContext";

const STATUS_BADGE: Record<IntegrityStatus, string> = {
  verified: "bg-emerald-50 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300",
  failed: "bg-red-50 text-red-700 dark:bg-red-950 dark:text-red-300",
  missing: "bg-slate-200 text-slate-700 dark:bg-slate-800 dark:text-slate-300",
  needs_reverification: "bg-amber-50 text-amber-700 dark:bg-amber-950 dark:text-amber-300",
};

export function EvidenceIntegrityPage() {
  const { activeOrg } = useOrg();
  const [report, setReport] = useState<EvidenceIntegrityReport | null>(null);
  const [filter, setFilter] = useState<string>("");
  const [loading, setLoading] = useState(false);
  const [verifying, setVerifying] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const canVerify = activeOrg && activeOrg.role !== "viewer";
  const canEdit =
    activeOrg?.role === "owner" ||
    activeOrg?.role === "admin" ||
    activeOrg?.role === "editor";

  const loadReport = async () => {
    if (!activeOrg) return;
    setLoading(true);
    setError(null);
    try {
      setReport(await api.getEvidenceIntegrity(activeOrg.id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load evidence integrity.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadReport();
  }, [activeOrg?.id]);

  const handleVerifyAll = async () => {
    if (!activeOrg) return;
    setVerifying(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await api.verifyEvidenceIntegrity(activeOrg.id);
      setReport(updated);
      setNotice(
        `Integrity check completed: ${updated.verified_count} verified, ${updated.failed_count} failed, ${updated.missing_count} missing, ${updated.needs_reverification_count} need reverification.`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Integrity check failed.");
    } finally {
      setVerifying(false);
    }
  };

  const handleReverify = async (spanId: string, realign: boolean) => {
    if (!activeOrg) return;
    setError(null);
    setNotice(null);
    try {
      const updatedItem = await api.reverifyEvidenceSpan(activeOrg.id, spanId, realign);
      setNotice(`Span ${updatedItem.claim_key} reverified: status is '${updatedItem.status}'.`);
      await loadReport();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Reverification failed.");
    }
  };

  if (!activeOrg) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-8 text-sm text-slate-500 dark:border-slate-800 dark:bg-slate-900">
        Create or select an organization to monitor Evidence Integrity.
      </div>
    );
  }

  const filteredItems = (report?.items || []).filter(
    (i) => !filter || i.status === filter
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900 dark:text-white">
            Evidence Integrity
          </h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Verify SHA-256 checksums, character offsets, missing sources, and document version drift.
          </p>
        </div>
        {canVerify && (
          <button
            onClick={handleVerifyAll}
            disabled={verifying}
            className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
          >
            <RefreshCw className={`h-4 w-4 ${verifying ? "animate-spin" : ""}`} />
            {verifying ? "Verifying…" : "Run Integrity Check"}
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

      {report && (
        <div className="grid gap-3 sm:grid-cols-4">
          <div className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
            <p className="text-xs text-slate-500">Verified</p>
            <p className="mt-1 text-2xl font-semibold text-emerald-600">{report.verified_count}</p>
          </div>
          <div className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
            <p className="text-xs text-slate-500">Failed</p>
            <p className="mt-1 text-2xl font-semibold text-red-600">{report.failed_count}</p>
          </div>
          <div className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
            <p className="text-xs text-slate-500">Missing Source</p>
            <p className="mt-1 text-2xl font-semibold text-slate-600">{report.missing_count}</p>
          </div>
          <div className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
            <p className="text-xs text-slate-500">Needs Reverification</p>
            <p className="mt-1 text-2xl font-semibold text-amber-600">
              {report.needs_reverification_count}
            </p>
          </div>
        </div>
      )}

      <div className="flex gap-2">
        <select
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
          className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm dark:border-slate-800 dark:bg-slate-900"
        >
          <option value="">All statuses</option>
          <option value="verified">verified</option>
          <option value="failed">failed</option>
          <option value="missing">missing</option>
          <option value="needs_reverification">needs_reverification</option>
        </select>
      </div>

      <div className="rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900 overflow-hidden">
        {loading ? (
          <div className="p-6 text-sm text-slate-500">Loading evidence spans…</div>
        ) : filteredItems.length === 0 ? (
          <div className="p-8 text-center">
            <ShieldCheck className="mx-auto h-8 w-8 text-slate-300 dark:text-slate-600" />
            <p className="mt-2 text-sm text-slate-500">No evidence spans match the current filter.</p>
          </div>
        ) : (
          <div className="divide-y divide-slate-100 dark:divide-slate-800">
            {filteredItems.map((item) => (
              <div key={item.span_id} className="p-4 space-y-2 text-xs">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    {item.status === "verified" ? (
                      <ShieldCheck className="h-4 w-4 text-emerald-600" />
                    ) : item.status === "needs_reverification" ? (
                      <AlertTriangle className="h-4 w-4 text-amber-600" />
                    ) : (
                      <ShieldAlert className="h-4 w-4 text-red-600" />
                    )}
                    <span className="font-mono font-semibold text-indigo-600">
                      {item.claim_key}
                    </span>
                    <span className="text-slate-600 dark:text-slate-300">
                      → {item.document_title} (v{item.version_number}, chars {item.char_start}–{item.char_end})
                    </span>
                  </div>
                  <span
                    className={`rounded-full px-2.5 py-0.5 text-[10px] font-semibold uppercase ${
                      STATUS_BADGE[item.status]
                    }`}
                  >
                    {item.status}
                  </span>
                </div>
                <p className="italic text-slate-600 dark:text-slate-400">
                  &ldquo;{item.excerpt}&rdquo;
                </p>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-slate-500">{item.reason}</span>
                  {canEdit && (
                    <div className="flex gap-2">
                      <button
                        onClick={() => handleReverify(item.span_id, false)}
                        className="rounded border border-slate-200 px-2.5 py-1 hover:bg-slate-50 dark:border-slate-700"
                      >
                        Reverify
                      </button>
                      {!item.is_current_document_version && (
                        <button
                          onClick={() => handleReverify(item.span_id, true)}
                          className="rounded bg-indigo-600 px-2.5 py-1 text-white hover:bg-indigo-700"
                        >
                          Realign to Current Version
                        </button>
                      )}
                    </div>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Integrity Check History */}
      {report && report.history.length > 0 && (
        <div className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-3 flex items-center gap-1.5">
            <History className="h-4 w-4" /> Integrity Check History
          </h2>
          <div className="space-y-2 text-xs">
            {report.history.map((h) => (
              <div
                key={h.id}
                className="flex items-center justify-between rounded bg-slate-50 px-3 py-2 dark:bg-slate-800/60"
              >
                <span>
                  <span className="font-mono font-medium text-indigo-600">{h.action}</span> by{" "}
                  {h.actor_email || "user"}
                </span>
                <span className="text-slate-400">
                  {new Date(h.created_at).toLocaleString()}
                </span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
