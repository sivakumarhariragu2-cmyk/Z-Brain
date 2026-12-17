import { useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../lib/api";
import { useOrg } from "../contexts/OrgContext";

export function AcceptInvitePage() {
  const [searchParams] = useSearchParams();
  const token = searchParams.get("token") || "";
  const [status, setStatus] = useState<"idle" | "submitting" | "done" | "error">("idle");
  const [error, setError] = useState<string | null>(null);
  const { refreshOrgs, selectOrg } = useOrg();
  const navigate = useNavigate();

  useEffect(() => {
    if (!token) {
      setStatus("error");
      setError("Missing invitation token.");
    }
  }, [token]);

  const handleAccept = async () => {
    setStatus("submitting");
    setError(null);
    try {
      const org = await api.acceptInvitation(token);
      await refreshOrgs();
      selectOrg(org.id);
      setStatus("done");
      navigate("/", { replace: true });
    } catch (err) {
      setStatus("error");
      setError(err instanceof Error ? err.message : "Unable to accept invitation.");
    }
  };

  return (
    <div className="mx-auto max-w-md py-16">
      <div className="rounded-2xl border border-slate-200 bg-white p-8 shadow-sm dark:border-slate-800 dark:bg-slate-900">
        <h1 className="text-xl font-semibold text-slate-900 dark:text-white">
          Organization Invitation
        </h1>
        <p className="mt-2 text-sm text-slate-500 dark:text-slate-400">
          Confirm below to join the invited organization with your verified account email.
        </p>

        {error && (
          <div className="mt-4 rounded-lg border border-red-200 bg-red-50 p-3 text-sm text-red-700 dark:border-red-900/50 dark:bg-red-950/40 dark:text-red-300">
            {error}
          </div>
        )}

        <div className="mt-6 flex gap-3">
          <button
            onClick={handleAccept}
            disabled={!token || status === "submitting"}
            className="flex-1 rounded-lg bg-indigo-600 px-4 py-2.5 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
          >
            {status === "submitting" ? "Joining…" : "Accept Invitation"}
          </button>
          <button
            onClick={() => navigate("/")}
            className="rounded-lg border border-slate-200 px-4 py-2.5 text-sm font-medium text-slate-700 hover:bg-slate-100 dark:border-slate-700 dark:text-slate-300 dark:hover:bg-slate-800"
          >
            Cancel
          </button>
        </div>
      </div>
    </div>
  );
}
