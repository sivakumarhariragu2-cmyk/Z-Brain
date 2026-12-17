import { Link } from "react-router-dom";
import type { NavItem } from "../lib/navigation";

export function PhasePlaceholderPage({ item }: { item: NavItem }) {
  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-8 dark:border-slate-800 dark:bg-slate-900">
      <div className="flex items-center gap-2">
        <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-xs font-semibold text-indigo-700 dark:bg-indigo-950 dark:text-indigo-300">
          Scheduled for Phase {item.phase}
        </span>
      </div>
      <h1 className="mt-3 text-2xl font-semibold text-slate-900 dark:text-white">
        {item.label}
      </h1>
      <p className="mt-2 max-w-2xl text-sm text-slate-600 dark:text-slate-300">
        {item.capabilitySummary}
      </p>
      <div className="mt-6">
        <Link
          to="/"
          className="inline-flex items-center rounded-lg border border-slate-200 px-3.5 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800"
        >
          Back to The Briefing
        </Link>
      </div>
    </div>
  );
}
