import React, { useEffect, useState } from "react";
import {
  Upload,
  FileText,
  Search,
  RefreshCw,
  AlertCircle,
  CheckCircle2,
  Layers,
  Clock,
  Sparkles,
} from "lucide-react";
import {
  api,
  type DocumentDetail,
  type DocumentSourceType,
  type DocumentSummary,
} from "../lib/api";
import { useOrg } from "../contexts/OrgContext";

const SOURCE_TYPES: DocumentSourceType[] = [
  "upload",
  "policy",
  "contract",
  "minutes",
  "wiki",
  "other",
];

export function DocumentsPage() {
  const { activeOrg } = useOrg();
  const [docs, setDocs] = useState<DocumentSummary[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<DocumentDetail | null>(null);

  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [sourceFilter, setSourceFilter] = useState("");

  const [loadingList, setLoadingList] = useState(false);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [reprocessing, setReprocessing] = useState(false);
  const [extracting, setExtracting] = useState(false);

  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [sourceType, setSourceType] = useState<DocumentSourceType>("policy");
  const [versionFile, setVersionFile] = useState<File | null>(null);
  const [activeTab, setActiveTab] = useState<"text" | "chunks" | "versions">("text");
  const [ocrDraft, setOcrDraft] = useState("");
  const [verifyingOcr, setVerifyingOcr] = useState(false);

  const canEdit =
    activeOrg?.role === "owner" ||
    activeOrg?.role === "admin" ||
    activeOrg?.role === "editor";

  const fetchList = async () => {
    if (!activeOrg) return;
    setLoadingList(true);
    setError(null);
    try {
      const list = await api.listDocuments(activeOrg.id, {
        search: search || undefined,
        status: statusFilter || undefined,
        source_type: sourceFilter || undefined,
      });
      setDocs(list);
      if (list.length > 0 && !list.some((d) => d.id === selectedId)) {
        setSelectedId(list[0].id);
      } else if (list.length === 0) {
        setSelectedId(null);
        setDetail(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load documents.");
    } finally {
      setLoadingList(false);
    }
  };

  useEffect(() => {
    fetchList();
  }, [activeOrg?.id, statusFilter, sourceFilter]);

  useEffect(() => {
    if (!activeOrg || !selectedId) {
      setDetail(null);
      return;
    }
    setLoadingDetail(true);
    api
      .getDocument(activeOrg.id, selectedId)
      .then((d) => {
        setDetail(d);
        setOcrDraft(d.extracted_text || "");
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load detail."))
      .finally(() => setLoadingDetail(false));
  }, [activeOrg?.id, selectedId]);

  const handleUpload = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeOrg || !file) return;
    setUploading(true);
    setError(null);
    setNotice(null);
    try {
      const res = await api.uploadDocument(activeOrg.id, file, {
        title: title || undefined,
        source_type: sourceType,
      });
      if (res.duplicate) {
        setNotice(
          `Duplicate detected (${res.duplicate_reason}): matched existing document '${res.document.title}'. No duplicate record was created.`
        );
      } else {
        setNotice(
          `Ingested '${res.document.title}' (v${res.version.version_number}, ${res.version.chunk_count} chunks).`
        );
      }
      setFile(null);
      setTitle("");
      setSelectedId(res.document.id);
      await fetchList();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed.");
    } finally {
      setUploading(false);
    }
  };

  const handleUploadNewVersion = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!activeOrg || !detail || !versionFile) return;
    setUploading(true);
    setError(null);
    setNotice(null);
    try {
      const res = await api.uploadDocument(activeOrg.id, versionFile, {
        document_id: detail.id,
      });
      if (res.duplicate) {
        setNotice(
          `Duplicate content detected (${res.duplicate_reason}): no new version created.`
        );
      } else {
        setNotice(
          `Added version v${res.version.version_number} (${res.version.chunk_count} chunks); previous version preserved.`
        );
      }
      setVersionFile(null);
      await fetchList();
      const refreshed = await api.getDocument(activeOrg.id, detail.id);
      setDetail(refreshed);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Version upload failed.");
    } finally {
      setUploading(false);
    }
  };

  const handleReprocess = async () => {
    if (!activeOrg || !detail) return;
    setReprocessing(true);
    setError(null);
    setNotice(null);
    try {
      const updated = await api.reprocessDocument(activeOrg.id, detail.id);
      setDetail(updated);
      setNotice(`Reprocessed '${updated.title}' (${updated.chunks.length} chunks).`);
      await fetchList();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Reprocessing failed.");
    } finally {
      setReprocessing(false);
    }
  };

  const handleExtractClaims = async () => {
    if (!activeOrg || !detail) return;
    setExtracting(true);
    setError(null);
    setNotice(null);
    try {
      const res = await api.extractClaimsFromDocument(activeOrg.id, detail.id);
      setNotice(
        `Extracted ${res.extracted_count} claim(s) from '${detail.title}' (${res.skipped_duplicates} near-duplicates skipped).`
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Claim extraction failed.");
    } finally {
      setExtracting(false);
    }
  };

  if (!activeOrg) {
    return (
      <div className="rounded-xl border border-slate-200 bg-white p-8 text-sm text-slate-500 dark:border-slate-800 dark:bg-slate-900">
        Create or select an organization to manage documents.
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-semibold text-slate-900 dark:text-white">
          Documents
        </h1>
        <p className="text-sm text-slate-500 dark:text-slate-400">
          Ingest PDF (digital, scanned, or handwritten), DOCX, TXT, JPG, and PNG files with OCR confidence verification, SHA-256 deduplication, and source-span chunking.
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

      {canEdit && (
        <form
          onSubmit={handleUpload}
          className="rounded-xl border border-slate-200 bg-white p-5 dark:border-slate-800 dark:bg-slate-900"
        >
          <div className="grid gap-3 md:grid-cols-4 items-end">
            <div className="md:col-span-2">
              <label className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1">
                Document or Handwritten Image (.pdf, .docx, .txt, .jpg, .jpeg, .png — max 25 MB)
              </label>
              <input
                type="file"
                accept=".pdf,.docx,.txt,.jpg,.jpeg,.png"
                onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                className="w-full rounded-lg border border-slate-300 bg-slate-50 px-3 py-1.5 text-sm dark:border-slate-700 dark:bg-slate-800"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-slate-600 dark:text-slate-400 mb-1">
                Title (optional)
              </label>
              <input
                value={title}
                onChange={(e) => setTitle(e.target.value)}
                placeholder="Defaults to filename"
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-800"
              />
            </div>
            <div className="flex gap-2">
              <select
                value={sourceType}
                onChange={(e) => setSourceType(e.target.value as DocumentSourceType)}
                className="rounded-lg border border-slate-300 px-2.5 py-2 text-sm dark:border-slate-700 dark:bg-slate-800"
              >
                {SOURCE_TYPES.map((t) => (
                  <option key={t} value={t}>
                    {t}
                  </option>
                ))}
              </select>
              <button
                type="submit"
                disabled={!file || uploading}
                className="flex-1 inline-flex items-center justify-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
              >
                <Upload className="h-4 w-4" />
                {uploading ? "Ingesting…" : "Upload"}
              </button>
            </div>
          </div>
        </form>
      )}

      {/* Search & Filters */}
      <div className="flex flex-wrap gap-3">
        <div className="relative flex-1 min-w-[200px]">
          <Search className="absolute left-3 top-2.5 h-4 w-4 text-slate-400" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && fetchList()}
            placeholder="Search documents by title (Enter)…"
            className="w-full rounded-lg border border-slate-200 bg-white pl-9 pr-3 py-2 text-sm dark:border-slate-800 dark:bg-slate-900"
          />
        </div>
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm dark:border-slate-800 dark:bg-slate-900"
        >
          <option value="">All statuses</option>
          <option value="ready">ready</option>
          <option value="processing">processing</option>
          <option value="failed">failed</option>
          <option value="pending">pending</option>
        </select>
        <select
          value={sourceFilter}
          onChange={(e) => setSourceFilter(e.target.value)}
          className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm dark:border-slate-800 dark:bg-slate-900"
        >
          <option value="">All source types</option>
          {SOURCE_TYPES.map((t) => (
            <option key={t} value={t}>
              {t}
            </option>
          ))}
        </select>
      </div>

      {/* Master-Detail */}
      <div className="grid gap-6 lg:grid-cols-12">
        <div className="lg:col-span-5 rounded-xl border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900 overflow-hidden">
          {loadingList ? (
            <div className="p-6 text-sm text-slate-500">Loading documents…</div>
          ) : docs.length === 0 ? (
            <div className="p-8 text-center">
              <FileText className="mx-auto h-8 w-8 text-slate-300 dark:text-slate-600" />
              <p className="mt-2 text-sm font-medium text-slate-700 dark:text-slate-300">
                No documents yet
              </p>
              <p className="mt-1 text-xs text-slate-500">
                Upload a PDF, DOCX, or TXT file above to begin ingestion.
              </p>
            </div>
          ) : (
            <div className="divide-y divide-slate-100 dark:divide-slate-800">
              {docs.map((d) => (
                <button
                  key={d.id}
                  onClick={() => setSelectedId(d.id)}
                  className={`w-full text-left px-4 py-3 transition-colors ${
                    selectedId === d.id
                      ? "bg-indigo-50/70 dark:bg-indigo-950/40"
                      : "hover:bg-slate-50 dark:hover:bg-slate-800/40"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium text-sm text-slate-900 dark:text-white truncate">
                      {d.title}
                    </span>
                    <span
                      className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${
                        d.status === "ready"
                          ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300"
                          : d.status === "failed"
                          ? "bg-red-50 text-red-700 dark:bg-red-950 dark:text-red-300"
                          : "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300"
                      }`}
                    >
                      {d.status}
                    </span>
                  </div>
                  <div className="mt-1 flex items-center gap-3 text-xs text-slate-500">
                    <span>{d.source_type}</span>
                    <span>·</span>
                    <span>v{d.version_count}</span>
                    <span>·</span>
                    <span className="font-mono">{d.content_sha256.slice(0, 10)}…</span>
                  </div>
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="lg:col-span-7 rounded-xl border border-slate-200 bg-white p-6 dark:border-slate-800 dark:bg-slate-900">
          {loadingDetail ? (
            <div className="text-sm text-slate-500">Loading document details…</div>
          ) : !detail ? (
            <div className="py-12 text-center text-sm text-slate-500">
              Select a document to inspect extracted text, chunks, and version history.
            </div>
          ) : (
            <div className="space-y-5">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <h2 className="text-lg font-semibold text-slate-900 dark:text-white">
                    {detail.title}
                  </h2>
                  <p className="text-xs text-slate-500 font-mono mt-0.5">
                    SHA-256: {detail.content_sha256}
                  </p>
                </div>
                {canEdit && (
                  <div className="flex items-center gap-2">
                    <button
                      onClick={handleExtractClaims}
                      disabled={extracting}
                      className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
                    >
                      <Sparkles className="h-3.5 w-3.5" />
                      {extracting ? "Extracting…" : "Extract Claims"}
                    </button>
                    <button
                      onClick={handleReprocess}
                      disabled={reprocessing}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800"
                    >
                      <RefreshCw className={`h-3.5 w-3.5 ${reprocessing ? "animate-spin" : ""}`} />
                      Reprocess
                    </button>
                  </div>
                )}
              </div>

              {canEdit && (
                <form
                  onSubmit={handleUploadNewVersion}
                  className="flex flex-wrap items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 p-3 dark:border-slate-800 dark:bg-slate-800/40"
                >
                  <input
                    type="file"
                    accept=".pdf,.docx,.txt,.jpg,.jpeg,.png"
                    onChange={(e) => setVersionFile(e.target.files?.[0] ?? null)}
                    className="flex-1 text-xs"
                  />
                  <button
                    type="submit"
                    disabled={!versionFile || uploading}
                    className="rounded-md bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
                  >
                    Upload New Version
                  </button>
                </form>
              )}

              <div className="flex gap-4 border-b border-slate-200 dark:border-slate-800 text-sm">
                <button
                  onClick={() => setActiveTab("text")}
                  className={`pb-2 font-medium ${
                    activeTab === "text"
                      ? "border-b-2 border-indigo-600 text-indigo-600"
                      : "text-slate-500"
                  }`}
                >
                  Extracted Text
                </button>
                <button
                  onClick={() => setActiveTab("chunks")}
                  className={`pb-2 font-medium flex items-center gap-1.5 ${
                    activeTab === "chunks"
                      ? "border-b-2 border-indigo-600 text-indigo-600"
                      : "text-slate-500"
                  }`}
                >
                  <Layers className="h-3.5 w-3.5" />
                  Chunks ({detail.chunks.length})
                </button>
                <button
                  onClick={() => setActiveTab("versions")}
                  className={`pb-2 font-medium flex items-center gap-1.5 ${
                    activeTab === "versions"
                      ? "border-b-2 border-indigo-600 text-indigo-600"
                      : "text-slate-500"
                  }`}
                >
                  <Clock className="h-3.5 w-3.5" />
                  Versions ({detail.versions.length})
                </button>
              </div>

              {detail.ocr_metadata && (
                <div
                  className={`rounded-lg border p-3.5 text-xs space-y-2 ${
                    detail.ocr_metadata.requires_verification && !detail.ocr_metadata.verified_by_human
                      ? "border-amber-300 bg-amber-50/70 text-amber-900 dark:border-amber-800 dark:bg-amber-950/30 dark:text-amber-200"
                      : "border-emerald-200 bg-emerald-50/60 text-emerald-900 dark:border-emerald-900 dark:bg-emerald-950/20 dark:text-emerald-200"
                  }`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold">
                      OCR Status ({detail.ocr_metadata.extraction_method}) · Confidence:{" "}
                      {(detail.ocr_metadata.average_confidence * 100).toFixed(1)}%
                    </span>
                    <span className="rounded bg-white/80 px-2 py-0.5 font-semibold uppercase dark:bg-slate-900">
                      {detail.ocr_metadata.verified_by_human
                        ? "Human Verified"
                        : detail.ocr_metadata.requires_verification
                          ? "Needs Verification"
                          : "OCR Ready"}
                    </span>
                  </div>
                  {detail.ocr_metadata.warnings.map((w, idx) => (
                    <p key={idx}>{w}</p>
                  ))}
                  {canEdit && detail.ocr_metadata.requires_verification && !detail.ocr_metadata.verified_by_human && (
                    <div className="space-y-2 pt-1">
                      <textarea
                        rows={4}
                        value={ocrDraft}
                        onChange={(e) => setOcrDraft(e.target.value)}
                        className="w-full rounded border border-amber-300 bg-white p-2 font-mono text-xs text-slate-800 dark:border-amber-700 dark:bg-slate-900 dark:text-slate-100"
                      />
                      <button
                        type="button"
                        disabled={verifyingOcr || !ocrDraft.trim()}
                        onClick={async () => {
                          if (!activeOrg) return;
                          setVerifyingOcr(true);
                          setError(null);
                          try {
                            const updated = await api.verifyOcrDocument(activeOrg.id, detail.id, ocrDraft);
                            setDetail(updated);
                            setNotice("OCR text verified and re-chunked. Claim extraction unlocked.");
                          } catch (err) {
                            setError(err instanceof Error ? err.message : "OCR verification failed.");
                          } finally {
                            setVerifyingOcr(false);
                          }
                        }}
                        className="rounded bg-indigo-600 px-3 py-1.5 font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
                      >
                        {verifyingOcr ? "Saving…" : "Confirm & Verify OCR Text"}
                      </button>
                    </div>
                  )}
                </div>
              )}

              {activeTab === "text" && (
                <pre className="max-h-96 overflow-y-auto whitespace-pre-wrap rounded-lg bg-slate-50 p-4 text-xs text-slate-800 dark:bg-slate-950 dark:text-slate-200">
                  {detail.extracted_text || "No extracted text."}
                </pre>
              )}

              {activeTab === "chunks" && (
                <div className="max-h-96 overflow-y-auto space-y-2">
                  {detail.chunks.map((c) => (
                    <div
                      key={c.id}
                      className="rounded-lg border border-slate-200 p-3 text-xs dark:border-slate-800"
                    >
                      <div className="mb-1 flex items-center justify-between text-slate-500">
                        <span className="font-semibold">Chunk #{c.chunk_index}</span>
                        <span>
                          {c.page_number ? `Page ${c.page_number} · ` : ""}
                          chars {c.char_start}–{c.char_end} · ~{c.token_count} words
                        </span>
                      </div>
                      <p className="whitespace-pre-wrap text-slate-700 dark:text-slate-300">
                        {c.content}
                      </p>
                    </div>
                  ))}
                </div>
              )}

              {activeTab === "versions" && (
                <div className="space-y-2">
                  {detail.versions.map((v) => (
                    <div
                      key={v.id}
                      className="rounded-lg border border-slate-200 p-3 text-xs dark:border-slate-800"
                    >
                      <div className="flex items-center justify-between font-medium">
                        <span>
                          Version v{v.version_number}{" "}
                          {v.id === detail.current_version_id && (
                            <span className="ml-1 rounded bg-indigo-50 px-1.5 py-0.5 text-[10px] text-indigo-700 dark:bg-indigo-950 dark:text-indigo-300">
                              current
                            </span>
                          )}
                        </span>
                        <span className="text-slate-500">{v.chunk_count} chunks</span>
                      </div>
                      <p className="mt-1 font-mono text-slate-500">
                        {v.content_sha256} · {v.byte_size ?? 0} bytes
                      </p>
                      <p className="mt-0.5 text-slate-400">
                        Valid from {new Date(v.valid_from).toLocaleString()}
                        {v.valid_until
                          ? ` until ${new Date(v.valid_until).toLocaleString()}`
                          : " (active)"}
                      </p>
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
