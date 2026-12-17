import React, { useEffect, useState } from "react";
import {
  Network,
  Search,
  FileText,
  Scale,
  Users,
  Plus,
  AlertCircle,
  CheckCircle2,
  Trash2,
} from "lucide-react";
import {
  api,
  type BlastRadiusAnalysis,
  type ClaimSummary,
  type DependencyType,
  type ImpactedClaimItem,
} from "../lib/api";
import { useOrg } from "../contexts/OrgContext";

const DEP_TYPES: DependencyType[] = [
  "impacts",
  "depends_on",
  "derived_from",
  "constrains",
  "implements",
];

const LEVEL_STYLES: Record<string, string> = {
  direct: "border-red-300 bg-red-50/70 dark:border-red-900 dark:bg-red-950/30",
  indirect: "border-amber-300 bg-amber-50/70 dark:border-amber-900 dark:bg-amber-950/30",
  potential: "border-dashed border-slate-300 bg-slate-50 dark:border-slate-700 dark:bg-slate-800/40",
};

export function BlastRadiusPage() {
  const { activeOrg } = useOrg();
  const [claims, setClaims] = useState<ClaimSummary[]>([]);
  const [search, setSearch] = useState("");
  const [selectedClaimId, setSelectedClaimId] = useState<string>("");
  const [maxDepth, setMaxDepth] = useState(6);

  const [analysis, setAnalysis] = useState<BlastRadiusAnalysis | null>(null);
  const [selectedNode, setSelectedNode] = useState<ImpactedClaimItem | null>(null);

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  // Add dependency form
  const [targetClaimId, setTargetClaimId] = useState("");
  const [depType, setDepType] = useState<DependencyType>("impacts");
  const [depNotes, setDepNotes] = useState("");

  const canEdit =
    activeOrg?.role === "owner" ||
    activeOrg?.role === "admin" ||
    activeOrg?.role === "editor";

  useEffect(() => {
    if (!activeOrg) return;
    api
      .listClaims(activeOrg.id)
      .then((list) => {
        setClaims(list);
        if (list.length > 0 && !list.some((c) => c.id === selectedClaimId)) {
          setSelectedClaimId(list[0].id);
        }
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load claims."));
  }, [activeOrg?.id]);

  const loadBlastRadius = async () => {
    if (!activeOrg || !selectedClaimId) {
      setAnalysis(null);
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await api.analyzeBlastRadius(activeOrg.id, selectedClaimId, maxDepth);
      setAnalysis(res);
      setSelectedNode(res.impacted_claims[0] ?? null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to compute blast radius.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadBlastRadius();
  }, [activeOrg?.id, selectedClaimId, maxDepth]);

  const handleAddDependency = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeOrg || !selectedClaimId || !targetClaimId) return;
    setError(null);
    setNotice(null);
    try {
      await api.createDependency(activeOrg.id, {
        from_claim_id: selectedClaimId,
        to_claim_id: targetClaimId,
        dependency_type: depType,
        notes: depNotes || undefined,
      });
      setDepNotes("");
      setNotice("Dependency relationship recorded.");
      await loadBlastRadius();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create dependency.");
    }
  };

  const handleConfirmCandidate = async (item: ImpactedClaimItem) => {
    if (!activeOrg || !analysis) return;
    setError(null);
    try {
      await api.createDependency(activeOrg.id, {
        from_claim_id: analysis.root_claim_id,
        to_claim_id: item.claim_id,
        dependency_type: "impacts",
        notes: item.explanation,
      });
      setNotice(`Confirmed dependency ${analysis.root_claim_key} → ${item.claim_key}.`);
      await loadBlastRadius();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to confirm dependency.");
    }
  };

  const handleDeleteEdge = async (depId: string) => {
    if (!activeOrg) return;
    setError(null);
    try {
      await api.deleteDependency(activeOrg.id, depId);
      setNotice("Dependency removed.");
      await loadBlastRadius();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to remove dependency.");
    }
  };

  if (!activeOrg) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-8 text-sm text-slate-500 dark:border-slate-800 dark:bg-slate-900">
        Create or select an organization to analyze Blast Radius.
      </div>
    );
  }

  const filteredClaims = claims.filter(
    (c) =>
      !search ||
      c.claim_key.toLowerCase().includes(search.toLowerCase()) ||
      (c.statement || "").toLowerCase().includes(search.toLowerCase())
  );

  const directNodes = analysis?.impacted_claims.filter((n) => n.impact_level === "direct") ?? [];
  const indirectNodes = analysis?.impacted_claims.filter((n) => n.impact_level === "indirect") ?? [];
  const potentialNodes = analysis?.impacted_claims.filter((n) => n.impact_level === "potential") ?? [];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold text-slate-900 dark:text-white">
          Blast Radius Analysis
        </h1>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Trace confirmed direct/indirect claim dependencies, impacted documents, contradictions, and potential risks.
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

      {/* Claim Selector */}
      <div className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900 grid gap-3 md:grid-cols-4 items-center">
        <div className="relative">
          <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter claims…"
            className="w-full rounded-lg border border-slate-300 pl-9 pr-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-800"
          />
        </div>
        <select
          value={selectedClaimId}
          onChange={(e) => setSelectedClaimId(e.target.value)}
          className="md:col-span-2 rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-800"
        >
          {filteredClaims.length === 0 ? (
            <option value="">No claims available</option>
          ) : (
            filteredClaims.map((c) => (
              <option key={c.id} value={c.id}>
                {c.claim_key}: {(c.statement || "").slice(0, 75)}
              </option>
            ))
          )}
        </select>
        <div className="flex items-center gap-2 text-sm">
          <label className="text-xs text-slate-500 whitespace-nowrap">Max Depth:</label>
          <select
            value={maxDepth}
            onChange={(e) => setMaxDepth(Number(e.target.value))}
            className="flex-1 rounded-lg border border-slate-300 px-2.5 py-2 text-sm dark:border-slate-700 dark:bg-slate-800"
          >
            {[1, 2, 3, 4, 6, 8].map((d) => (
              <option key={d} value={d}>
                {d}
              </option>
            ))}
          </select>
        </div>
      </div>

      {loading ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-sm text-slate-500 dark:border-slate-800 dark:bg-slate-900">
          Calculating blast radius…
        </div>
      ) : !analysis ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500 dark:border-slate-800 dark:bg-slate-900">
          Select a claim to inspect its dependency graph and downstream impacts.
        </div>
      ) : (
        <div className="grid gap-6 lg:grid-cols-12">
          {/* Graph & Layers */}
          <div className="lg:col-span-8 space-y-5">
            {/* Root Node */}
            <div className="rounded-xl border-2 border-indigo-500 bg-indigo-50/50 p-4 dark:bg-indigo-950/30">
              <div className="flex items-center justify-between text-xs">
                <span className="font-mono font-bold text-indigo-700 dark:text-indigo-300">
                  ROOT CLAIM: {analysis.root_claim_key}
                </span>
                <span className="rounded bg-white px-2 py-0.5 text-[11px] font-medium dark:bg-slate-900">
                  {analysis.root_lifecycle_status}
                </span>
              </div>
              <p className="mt-1.5 text-sm font-medium text-slate-900 dark:text-white">
                {analysis.root_statement}
              </p>
            </div>

            {/* Dependency Layers */}
            {[
              { title: "Direct Impacts (Depth 1 — Confirmed)", items: directNodes },
              { title: "Indirect Impacts (Depth ≥ 2 — Confirmed)", items: indirectNodes },
              { title: "Potential Impacts (Unconfirmed — Shared Subject/Doc)", items: potentialNodes },
            ].map((group) => (
              <div
                key={group.title}
                className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900"
              >
                <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-3">
                  {group.title} ({group.items.length})
                </h2>
                {group.items.length === 0 ? (
                  <p className="text-xs text-slate-400">None in this layer.</p>
                ) : (
                  <div className="grid gap-2.5 sm:grid-cols-2">
                    {group.items.map((item) => (
                      <button
                        key={item.claim_id}
                        onClick={() => setSelectedNode(item)}
                        className={`text-left rounded-lg border p-3 transition ${
                          LEVEL_STYLES[item.impact_level]
                        } ${
                          selectedNode?.claim_id === item.claim_id
                            ? "ring-2 ring-indigo-500"
                            : ""
                        }`}
                      >
                        <div className="flex items-center justify-between text-xs">
                          <span className="font-mono font-semibold">{item.claim_key}</span>
                          <span className="text-[10px] uppercase font-medium">
                            {item.confirmed ? `${item.via_type} · d=${item.depth}` : "potential"}
                          </span>
                        </div>
                        <p className="mt-1 text-xs text-slate-800 dark:text-slate-200 line-clamp-2">
                          {item.statement}
                        </p>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            ))}

            {/* Explicit Edges */}
            {analysis.edges.length > 0 && (
              <div className="rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
                <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-2">
                  Confirmed Dependency Edges ({analysis.edges.length})
                </h2>
                <div className="space-y-1.5">
                  {analysis.edges.map((e) => (
                    <div
                      key={e.id}
                      className="flex items-center justify-between rounded bg-slate-50 px-3 py-1.5 text-xs dark:bg-slate-800/60"
                    >
                      <span>
                        <span className="font-mono font-semibold">{e.from_claim_key}</span>{" "}
                        <span className="text-indigo-600 font-medium">--[{e.dependency_type}]→</span>{" "}
                        <span className="font-mono font-semibold">{e.to_claim_key}</span>
                      </span>
                      {canEdit && (
                        <button
                          onClick={() => handleDeleteEdge(e.id)}
                          className="text-slate-400 hover:text-red-600"
                          title="Remove dependency"
                        >
                          <Trash2 className="h-3.5 w-3.5" />
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>

          {/* Right Detail Panel */}
          <div className="lg:col-span-4 space-y-4">
            <div className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900">
              <div className="flex items-center gap-2 text-sm font-semibold mb-3">
                <Network className="h-4 w-4 text-indigo-600" />
                Selected Node Impact Detail
              </div>
              {!selectedNode ? (
                <p className="text-xs text-slate-500">Select an impacted node to inspect its explanation.</p>
              ) : (
                <div className="space-y-3 text-xs">
                  <div className="flex items-center justify-between">
                    <span className="font-mono font-bold text-indigo-600">{selectedNode.claim_key}</span>
                    <span className="rounded bg-slate-100 px-2 py-0.5 uppercase font-semibold dark:bg-slate-800">
                      {selectedNode.impact_level}
                    </span>
                  </div>
                  <p className="text-sm text-slate-800 dark:text-slate-200">
                    {selectedNode.statement}
                  </p>
                  <div className="rounded-lg bg-slate-50 p-2.5 dark:bg-slate-800/60">
                    <span className="font-semibold block text-slate-600 dark:text-slate-300">
                      Why it is affected:
                    </span>
                    <p className="mt-0.5 text-slate-600 dark:text-slate-400">
                      {selectedNode.explanation}
                    </p>
                  </div>
                  <div className="text-slate-500">
                    Owner: {selectedNode.owner_email || "Unassigned"} · Status: {selectedNode.lifecycle_status}
                  </div>
                  {!selectedNode.confirmed && canEdit && (
                    <button
                      onClick={() => handleConfirmCandidate(selectedNode)}
                      className="w-full rounded-lg bg-indigo-600 px-3 py-2 text-xs font-medium text-white hover:bg-indigo-700"
                    >
                      Confirm as Explicit Dependency
                    </button>
                  )}
                </div>
              )}
            </div>

            {/* Impacted Documents & Contradictions & Owners */}
            <div className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900 space-y-4 text-xs">
              <div>
                <h3 className="font-semibold flex items-center gap-1.5 text-slate-700 dark:text-slate-200 mb-1.5">
                  <FileText className="h-3.5 w-3.5" /> Impacted Documents ({analysis.impacted_documents.length})
                </h3>
                {analysis.impacted_documents.length === 0 ? (
                  <p className="text-slate-400">None</p>
                ) : (
                  <ul className="space-y-1">
                    {analysis.impacted_documents.map((d) => (
                      <li key={d.document_id} className="text-slate-600 dark:text-slate-300">
                        • <span className="font-medium">{d.title}</span> ({d.relation_reason})
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              <div>
                <h3 className="font-semibold flex items-center gap-1.5 text-slate-700 dark:text-slate-200 mb-1.5">
                  <Scale className="h-3.5 w-3.5" /> Related Contradictions ({analysis.related_contradictions.length})
                </h3>
                {analysis.related_contradictions.length === 0 ? (
                  <p className="text-slate-400">None</p>
                ) : (
                  <ul className="space-y-1">
                    {analysis.related_contradictions.map((c) => (
                      <li key={c.contradiction_id} className="text-red-600 dark:text-red-400">
                        • {c.claim_a_key} vs {c.claim_b_key} ({c.status})
                      </li>
                    ))}
                  </ul>
                )}
              </div>

              <div>
                <h3 className="font-semibold flex items-center gap-1.5 text-slate-700 dark:text-slate-200 mb-1.5">
                  <Users className="h-3.5 w-3.5" /> Responsible Owners ({analysis.responsible_owners.length})
                </h3>
                <p className="text-slate-500">
                  {analysis.responsible_owners.length > 0
                    ? analysis.responsible_owners.join(", ")
                    : "No assigned owners on impacted claims"}
                </p>
              </div>
            </div>

            {canEdit && (
              <form
                onSubmit={handleAddDependency}
                className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900 space-y-3 text-xs"
              >
                <h3 className="font-semibold text-slate-800 dark:text-slate-200">
                  Link Downstream Dependency
                </h3>
                <select
                  required
                  value={targetClaimId}
                  onChange={(e) => setTargetClaimId(e.target.value)}
                  className="w-full rounded border border-slate-300 px-2.5 py-1.5 dark:border-slate-700 dark:bg-slate-800"
                >
                  <option value="">Select target claim…</option>
                  {claims
                    .filter((c) => c.id !== selectedClaimId)
                    .map((c) => (
                      <option key={c.id} value={c.id}>
                        {c.claim_key}: {(c.statement || "").slice(0, 45)}
                      </option>
                    ))}
                </select>
                <select
                  value={depType}
                  onChange={(e) => setDepType(e.target.value as DependencyType)}
                  className="w-full rounded border border-slate-300 px-2.5 py-1.5 dark:border-slate-700 dark:bg-slate-800"
                >
                  {DEP_TYPES.map((t) => (
                    <option key={t} value={t}>
                      {t}
                    </option>
                  ))}
                </select>
                <input
                  value={depNotes}
                  onChange={(e) => setDepNotes(e.target.value)}
                  placeholder="Optional explanation…"
                  className="w-full rounded border border-slate-300 px-2.5 py-1.5 dark:border-slate-700 dark:bg-slate-800"
                />
                <button
                  type="submit"
                  className="w-full inline-flex items-center justify-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-2 font-medium text-white hover:bg-indigo-700"
                >
                  <Plus className="h-3.5 w-3.5" /> Add Dependency
                </button>
              </form>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
