import { NavLink } from "react-router-dom";
import {
  LayoutDashboard,
  FileText,
  BookOpenCheck,
  Scale,
  Network,
  MessageSquareQuote,
  History,
  GitBranch,
  FlaskConical,
  ShieldCheck,
  Gauge,
  ClipboardList,
  CheckSquare,
  Settings,
  X,
} from "lucide-react";
import { NAV_ITEMS } from "../../lib/navigation";

const ICON_MAP: Record<string, React.ComponentType<{ className?: string }>> = {
  briefing: LayoutDashboard,
  documents: FileText,
  claims: BookOpenCheck,
  contradictions: Scale,
  "blast-radius": Network,
  answers: MessageSquareQuote,
  "time-machine": History,
  decisions: GitBranch,
  simulations: FlaskConical,
  evidence: ShieldCheck,
  "knowledge-debt": Gauge,
  "gap-interviews": ClipboardList,
  reviews: CheckSquare,
  settings: Settings,
};

interface SidebarProps {
  open: boolean;
  onClose: () => void;
}

export function Sidebar({ open, onClose }: SidebarProps) {
  return (
    <>
      {open && (
        <div
          className="fixed inset-0 z-30 bg-slate-900/50 lg:hidden"
          onClick={onClose}
        />
      )}
      <aside
        className={`fixed inset-y-0 left-0 z-40 w-64 transform border-r border-slate-200 bg-white transition-transform duration-200 dark:border-slate-800 dark:bg-slate-900 lg:static lg:translate-x-0 ${
          open ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        <div className="flex h-14 items-center justify-between border-b border-slate-200 px-4 dark:border-slate-800">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-600 text-sm font-bold text-white">
              Z
            </div>
            <div>
              <p className="text-sm font-semibold tracking-tight text-slate-900 dark:text-white">
                Z-Brain
              </p>
              <p className="text-[11px] text-slate-500 dark:text-slate-400">
                Knowledge CI
              </p>
            </div>
          </div>
          <button
            onClick={onClose}
            className="rounded-md p-1 text-slate-500 hover:bg-slate-100 dark:hover:bg-slate-800 lg:hidden"
            aria-label="Close navigation"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <nav className="h-[calc(100vh-3.5rem)] overflow-y-auto p-3 space-y-1">
          {NAV_ITEMS.map((item) => {
            const Icon = ICON_MAP[item.id] ?? LayoutDashboard;
            return (
              <NavLink
                key={item.id}
                to={item.path}
                end={item.path === "/"}
                onClick={onClose}
                className={({ isActive }) =>
                  `flex items-center justify-between rounded-lg px-3 py-2 text-sm font-medium transition-colors ${
                    isActive
                      ? "bg-indigo-50 text-indigo-700 dark:bg-indigo-950/60 dark:text-indigo-300"
                      : "text-slate-600 hover:bg-slate-100 hover:text-slate-900 dark:text-slate-400 dark:hover:bg-slate-800/70 dark:hover:text-slate-100"
                  }`
                }
              >
                <span className="flex items-center gap-2.5 truncate">
                  <Icon className="h-4 w-4 shrink-0" />
                  <span className="truncate">{item.label}</span>
                </span>
                {item.phase > 1 && (
                  <span className="ml-2 rounded bg-slate-100 px-1.5 py-0.5 text-[10px] font-medium text-slate-500 dark:bg-slate-800 dark:text-slate-400">
                    P{item.phase}
                  </span>
                )}
              </NavLink>
            );
          })}
        </nav>
      </aside>
    </>
  );
}
