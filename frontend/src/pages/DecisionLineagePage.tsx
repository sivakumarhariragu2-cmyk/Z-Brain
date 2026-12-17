import React, { useEffect, useState } from "react";
import {
  GitBranch,
  Plus,
  Search,
  AlertTriangle,
  CheckCircle2,
  FileText,
  Scale,
  History,
  Link2,
} from "lucide-react";
import {
  api,
  type ClaimSummary,
  type ContradictionSummary,
  type Decision,
  type DecisionEntityType,
  type DecisionLineage,
  type DecisionRelation,
  type DecisionStatus,
  type DecisionType,
  type DocumentSummary,
} from "../lib/api";
import { useOrg } from "../contexts/OrgContext";

const DECISION_TYPES: DecisionType[] = ["policy", "operational", "exception", "investment"];
const DECISION_STATUSES: DecisionStatus[] = ["proposed", "approved", "rejected", "reversed", "expired"];
const RELATIONS: DecisionRelation[] = [
  "based_on",
  "implements",
  "conflicts_with",
  "supersedes",
];

export function DecisionLineagePage() {
  const { activeOrg } = useOrg();
  const [decisions, setDecisions] = useState<Decision[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [lineage, setLineage] = useState<DecisionLineage | null>(null);

  const [claims, setClaims] = useState<ClaimSummary[]>([]);
  const [docs, setDocs] = useState<DocumentSummary[]>([]);
  const [contradictions, setContradictions] = useState<ContradictionSummary[]>([]);

  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Create Decision form
  const [showCreate, setShowCreate] = useState(false);
  const [title, setTitle] = useState("");
  const [rationale, setRationale] = useState("");
  const [dtype, setDtype] = useState<DecisionType>("policy");
  const [dstatus, setDstatus] = useState<DecisionStatus>("proposed");

  // Link Entity form
  const [linkType, setLinkType] = useState<DecisionEntityType>("claim");
  const [linkEntityId, setLinkEntityId] = useState("");
  const [linkRelation, setLinkRelation] = useState<DecisionRelation>("based_on");

  const canEdit =
    activeOrg?.role === "owner" ||
    activeOrg?.role === "admin" ||
    activeOrg?.role === "editor";

  const fetchDecisions = async () => {
    if (!activeOrg) return;
    setLoading(true);
    setError(null);
    try {
      const list = await api.listDecisions(activeOrg.id, {
        search: search || undefined,
        status: statusFilter || undefined,
      });
      setDecisions(list);
      if (list.length > 0 && !list.some((d) => d.id === selectedId)) {
        setSelectedId(list[0].id);
      } else if (list.length === 0) {
        setSelectedId(null);
        setLineage(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load decisions.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    if (!activeOrg) return;
    fetchDecisions();
    Promise.all([
      api.listClaims(activeOrg.id),
      api.listDocuments(activeOrg.id),
      api.listContradictions(activeOrg.id),
    ])
      .then(([c, d, x]) => {
        setClaims(c);
        setDocs(d);
        setContradictions(x);
      })
      .catch(() => {});
  }, [activeOrg?.id, statusFilter]);

  useEffect(() => {
    if (!activeOrg || !selectedId) {
      setLineage(null);
      return;
    }
    api
      .getDecisionLineage(activeOrg.id, selectedId)
      .then(setLineage)
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load lineage."));
  }, [activeOrg?.id, selectedId]);

  const handleCreateDecision = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeOrg) return;
    setError(null);
    setNotice(null);
    try {
      const created = await api.createDecision(activeOrg.id, {
        title,
        rationale: rationale || undefined,
        decision_type: dtype,
        status: dstatus,
      });
      setTitle("");
      setRationale("");
      setShowCreate(false);
      setSelectedId(created.id);
      setNotice(`Recorded decision '${created.title}'.`);
      await fetchDecisions();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create decision.");
    }
  };

  const handleLink = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeOrg || !lineage || !linkEntityId) return;
    setError(null);
    try {
      await api.addDecisionLink(activeOrg.id, lineage.decision.id, {
        entity_type: linkType,
        entity_id: linkEntityId,
        relation: linkRelation,
      });
      setLinkEntityId("");
      setLineage(await api.getDecisionLineage(activeOrg.id, lineage.decision.id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to link evidence.");
    }
  };

  const handleStatusChange = async (newStatus: DecisionStatus) => {
    if (!activeOrg || !lineage) return;
    setError(null);
    try {
      await api.updateDecisionStatus(activeOrg.id, lineage.decision.id, newStatus);
      setLineage(await api.getDecisionLineage(activeOrg.id, lineage.decision.id));
      await fetchDecisions();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update status.");
    }
  };

  if (!activeOrg) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-8 text-sm text-slate-500 dark:border-slate-800 dark:bg-slate-900">
        Create or select an organization to inspect Decision Lineage.
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold text-slate-900 dark:text-white">
            Decision Lineage
          </h1>
          <p className="text-sm text-slate-500 dark:text-slate-400">
            Trace business decisions to their supporting claims, opposing evidence, contradictions, and reviews.
          </p>
        </div>
        {canEdit && (
          <button
            onClick={() => setShowCreate((s) => !s)}
            className="inline-flex items-center gap-2 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700"
          >
            <Plus className="h-4 w-4" /> Record Decision
          </button>
        )}
      </div>

      {error && (
        <div className="rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700 dark:border-red-900/50 dark:bg-red-950/40 dark:text-red-300">
          {error}
        </div>
      )}
      {notice && (
        <div className="flex items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800 dark:border-emerald-900/50 dark:bg-emerald-950/40 dark:text-emerald-200">
          <CheckCircle2 className="h-4 w-4" />
          <span>{notice}</span>
        </div>
      )}

      {showCreate && canEdit && (
        <form
          onSubmit={handleCreateDecision}
          className="rounded-xl border border-slate-200 bg-white p-5 space-y-3 dark:border-slate-800 dark:bg-slate-900"
        >
          <input
            required
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="Decision title (e.g., Extend Enterprise Refund Window to 14 Days)"
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-800"
          />
          <textarea
            rows={2}
            value={rationale}
            onChange={(e) => setRationale(e.target.value)}
            placeholder="Rationale and business context…"
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-800"
          />
          <div className="flex flex-wrap gap-3">
            <select
              value={dtype}
              onChange={(e) => setDtype(e.target.value as DecisionType)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-800"
            >
              {DECISION_TYPES.map((t) => (
                <option key={t} value={t}>
                  {t}
                </option>
              ))}
            </select>
            <select
              value={dstatus}
              onChange={(e) => setDstatus(e.target.value as DecisionStatus)}
              className="rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-800"
            >
              {DECISION_STATUSES.map((s) => (
                <option key={s} value={s}>
                  {s}
                </option>
              ))}
            </select>
            <button
              type="submit"
              className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700"
            >
              Save Decision
            </button>
          </div>
        </form>
      )}

      {/* Search & Filter */}
      <div className="flex flex-wrap gap-3">
        <div className="relative flex-1 min-w-[200px]">
          <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && fetchDecisions()}
            placeholder="Search decisions (Enter)…"
            className="w-full rounded-lg border border-slate-200 bg-white pl-9 pr-3 py-2 text-sm dark:border-slate-800 dark:bg-slate-900"
          />
        </div>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm dark:border-slate-800 dark:bg-slate-900"
        >
          <option value="">All statuses</option>
          {DECISION_STATUSES.map((s) => (
            <option key={s} value={s}>
              {s}
            </option>
          ))}
        </select>
      </div>

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Decisions List */}
        <div className="lg:col-span-4 rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900 overflow-hidden">
          {loading ? (
            <div className="p-6 text-sm text-slate-500">Loading decisions…</div>
          ) : decisions.length === 0 ? (
            <div className="p-8 text-center">
              <GitBranch className="mx-auto h-8 w-8 text-slate-300 dark:text-slate-600" />
              <p className="mt-2 text-sm font-medium text-slate-700 dark:text-slate-300">
                No decisions recorded yet
              </p>
            </div>
          ) : (
            <div className="divide-y divide-slate-100 dark:divide-slate-800">
              {decisions.map((d) => (
                <button
                  key={d.id}
                  onClick={() => setSelectedId(d.id)}
                  className={`w-full text-left px-4 py-3 ${
                    selectedId === d.id
                      ? "bg-indigo-50/70 dark:bg-indigo-950/40"
                      : "hover:bg-slate-50 dark:hover:bg-slate-800/40"
                  }`}
                >
                  <div className="flex items-center justify-between text-xs">
                    <span className="uppercase font-semibold text-indigo-600">{d.decision_type}</span>
                    <span className="rounded bg-slate-100 px-2 py-0.5 text-[10px] font-semibold uppercase dark:bg-slate-800">
                      {d.status}
                    </span>
                  </div>
                  <p className="mt-1 text-sm font-medium text-slate-900 dark:text-white line-clamp-2">
                    {d.title}
                  </p>
                  <p className="mt-1 text-[11px] text-slate-500">{d.links.length} linked items</p>
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Lineage Workspace */}
        <div className="lg:col-span-8 rounded-xl border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
          {!lineage ? (
            <div className="py-12 text-center text-sm text-slate-500">
              Select a decision to inspect its evidence lineage and timeline.
            </div>
          ) : (
            <div className="space-y-6">
              <div className="flex flex-wrap items-start justify-between gap-3 border-b border-slate-200 pb-4 dark:border-slate-800">
                <div>
                  <h2 className="text-lg font-semibold text-slate-900 dark:text-white">
                    {lineage.decision.title}
                  </h2>
                  {lineage.decision.rationale && (
                    <p className="mt-1 text-sm text-slate-600 dark:text-slate-300">
                      {lineage.decision.rationale}
                    </p>
                  )}
                  <p className="mt-1 text-xs text-slate-400">
                    Owner: {lineage.decision.decided_by_email || "Pending"} ·{" "}
                    {lineage.decision.decided_at
                      ? `Decided ${new Date(lineage.decision.decided_at).toLocaleString()}`
                      : `Created ${new Date(lineage.decision.created_at).toLocaleString()}`}
                  </p>
                </div>

                {canEdit && (
                  <select
                    value={lineage.decision.status}
                    onChange={(e) => handleStatusChange(e.target.value as DecisionStatus)}
                    className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium dark:border-slate-700 dark:bg-slate-800"
                  >
                    {DECISION_STATUSES.map((s) => (
                      <option key={s} value={s}>
                        {s}
                      </option>
                    ))}
                  </select>
                )}
              </div>

              {lineage.has_outdated_or_disputed_evidence && (
                <div className="flex items-start gap-2 rounded-xl border border-amber-200 bg-amber-50 p-3.5 text-xs text-amber-800 dark:border-amber-900/50 dark:bg-amber-950/30 dark:text-amber-200">
                  <AlertTriangle className="h-4 w-4 shrink-0 mt-0.5" />
                  <span>
                    <strong>Evidence Drift Warning:</strong> One or more supporting claims, documents, or contradictions linked to this decision are disputed or have changed since the decision date.
                  </span>
                </div>
              )}

              {/* Visual Decision-to-Evidence Graph */}
              <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-4 dark:border-slate-800 dark:bg-slate-950/50">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-3">
                  Decision-to-Evidence Lineage Graph
                </h3>
                <div className="grid gap-4 md:grid-cols-3 items-center">
                  <div className="space-y-2">
                    <p className="text-[11px] font-semibold text-emerald-700 dark:text-emerald-400">
                      Supporting ({lineage.supporting_claims.length + lineage.documents.length})
                    </p>
                    {lineage.supporting_claims.map((c) => (
                      <div
                        key={c.claim_id}
                        className="rounded border border-emerald-200 bg-white p-2 text-xs dark:border-emerald-900 dark:bg-slate-900"
                      >
                        <span className="font-mono font-semibold">{c.claim_key}</span>
                        {(c.is_disputed || c.changed_since_decision) && (
                          <span className="ml-1 text-[10px] text-amber-600 font-semibold">
                            [{c.is_disputed ? "DISPUTED" : "CHANGED"}]
                          </span>
                        )}
                      </div>
                    ))}
                    {lineage.documents.map((d) => (
                      <div
                        key={d.document_id}
                        className="rounded border border-blue-200 bg-white p-2 text-xs dark:border-blue-900 dark:bg-slate-900"
                      >
                        <FileText className="inline h-3 w-3 mr-1 text-blue-600" />
                        {d.title}
                      </div>
                    ))}
                  </div>

                  <div className="rounded-xl border-2 border-indigo-500 bg-white p-3 text-center dark:bg-slate-900">
                    <span className="text-[10px] uppercase font-bold text-indigo-600">
                      Decision ({lineage.decision.status})
                    </span>
                    <p className="mt-1 text-xs font-semibold">{lineage.decision.title}</p>
                  </div>

                  <div className="space-y-2">
                    <p className="text-[11px] font-semibold text-red-700 dark:text-red-400">
                      Opposing &amp; Conflicts ({lineage.opposing_claims.length + lineage.contradictions.length})
                    </p>
                    {lineage.opposing_claims.map((c) => (
                      <div
                        key={c.claim_id}
                        className="rounded border border-red-200 bg-white p-2 text-xs dark:border-red-900 dark:bg-slate-900"
                      >
                        <span className="font-mono font-semibold">{c.claim_key}</span> ({c.relation})
                      </div>
                    ))}
                    {lineage.contradictions.map((x) => (
                      <div
                        key={x.contradiction_id}
                        className="rounded border border-red-200 bg-white p-2 text-xs dark:border-red-900 dark:bg-slate-900"
                      >
                        <Scale className="inline h-3 w-3 mr-1 text-red-600" />
                        {x.claim_a_key} vs {x.claim_b_key}
                      </div>
                    ))}
                  </div>
                </div>
              </div>

              {/* Link Evidence Form */}
              {canEdit && (
                <form
                  onSubmit={handleLink}
                  className="grid gap-2 sm:grid-cols-4 rounded-lg border border-slate-200 p-3 text-xs dark:border-slate-800"
                >
                  <select
                    value={linkType}
                    onChange={(e) => {
                      setLinkType(e.target.value as DecisionEntityType);
                      setLinkEntityId("");
                    }}
                    className="rounded border border-slate-300 px-2 py-1.5 dark:border-slate-700 dark:bg-slate-800"
                  >
                    <option value="claim">Claim</option>
                    <option value="document">Document</option>
                    <option value="contradiction">Contradiction</option>
                  </select>
                  <select
                    required
                    value={linkEntityId}
                    onChange={(e) => setLinkEntityId(e.target.value)}
                    className="rounded border border-slate-300 px-2 py-1.5 dark:border-slate-700 dark:bg-slate-800"
                  >
                    <option value="">Select {linkType}…</option>
                    {linkType === "claim" &&
                      claims.map((c) => (
                        <option key={c.id} value={c.id}>
                          {c.claim_key}: {(c.statement || "").slice(0, 40)}
                        </option>
                      ))}
                    {linkType === "document" &&
                      docs.map((d) => (
                        <option key={d.id} value={d.id}>
                          {d.title}
                        </option>
                      ))}
                    {linkType === "contradiction" &&
                      contradictions.map((x) => (
                        <option key={x.id} value={x.id}>
                          {x.claim_a_key} vs {x.claim_b_key}
                        </option>
                      ))}
                  </select>
                  <select
                    value={linkRelation}
                    onChange={(e) => setLinkRelation(e.target.value as DecisionRelation)}
                    className="rounded border border-slate-300 px-2 py-1.5 dark:border-slate-700 dark:bg-slate-800"
                  >
                    {RELATIONS.map((r) => (
                      <option key={r} value={r}>
                        {r}
                      </option>
                    ))}
                  </select>
                  <button
                    type="submit"
                    className="inline-flex items-center justify-center gap-1 rounded bg-indigo-600 px-3 py-1.5 font-medium text-white hover:bg-indigo-700"
                  >
                    <Link2 className="h-3.5 w-3.5" /> Link
                  </button>
                </form>
              )}

              {/* Evidence Excerpts & Timeline */}
              <div className="grid gap-4 md:grid-cols-2 text-xs">
                <div className="space-y-2">
                  <h3 className="font-semibold uppercase tracking-wider text-slate-500">
                    Supporting &amp; Opposing Evidence
                  </h3>
                  {[...lineage.supporting_claims, ...lineage.opposing_claims].map((c) => (
                    <div key={`${c.claim_id}-${c.relation}`} className="rounded-lg border border-slate-200 p-2.5 dark:border-slate-800">
                      <div className="flex justify-between font-semibold">
                        <span className="font-mono">{c.claim_key} ({c.stance})</span>
                        <span>{c.lifecycle_status}</span>
                      </div>
                      <p className="mt-1 text-slate-700 dark:text-slate-300">{c.statement}</p>
                      {c.evidence_excerpts[0] && (
                        <p className="mt-1 italic text-slate-500">&ldquo;{c.evidence_excerpts[0]}&rdquo;</p>
                      )}
                    </div>
                  ))}
                </div>

                <div className="space-y-2">
                  <h3 className="font-semibold uppercase tracking-wider text-slate-500 flex items-center gap-1">
                    <History className="h-3.5 w-3.5" /> Decision Timeline
                  </h3>
                  {lineage.timeline.map((t, idx) => (
                    <div key={idx} className="rounded-lg bg-slate-50 px-3 py-2 dark:bg-slate-800/60">
                      <span className="font-mono font-medium text-indigo-600">{t.action}</span>{" "}
                      by {t.actor_email || "user"}
                      <div className="text-[10px] text-slate-400">
                        {new Date(t.created_at).toLocaleString()}
                      </div>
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
