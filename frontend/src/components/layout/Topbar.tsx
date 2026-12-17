import { Link } from "react-router-dom";
import { Menu, Search, Sun, Moon, LogOut, Building2, Plus } from "lucide-react";
import { useAuth } from "../../contexts/AuthContext";
import { useOrg } from "../../contexts/OrgContext";
import { useTheme } from "../../contexts/ThemeContext";

interface TopbarProps {
  onOpenSidebar: () => void;
  onOpenCommandBar: () => void;
}

export function Topbar({ onOpenSidebar, onOpenCommandBar }: TopbarProps) {
  const { profile, user, signOut } = useAuth();
  const { orgs, activeOrg, loading: orgsLoading, selectOrg } = useOrg();
  const { theme, toggleTheme } = useTheme();

  return (
    <header className="sticky top-0 z-20 flex h-14 items-center justify-between border-b border-slate-200 bg-white/90 px-4 backdrop-blur dark:border-slate-800 dark:bg-slate-900/90">
      <div className="flex items-center gap-3">
        <button
          onClick={onOpenSidebar}
          className="rounded-md p-1.5 text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800 lg:hidden"
          aria-label="Open navigation"
        >
          <Menu className="h-5 w-5" />
        </button>

        <div className="flex items-center gap-2">
          <Building2 className="h-4 w-4 text-slate-400" />
          {orgs.length > 0 ? (
            <select
              value={activeOrg?.id ?? ""}
              onChange={(e) => selectOrg(e.target.value)}
              className="rounded-md border border-slate-200 bg-slate-50 px-2.5 py-1 text-sm font-medium text-slate-800 focus:border-indigo-500 focus:outline-none dark:border-slate-700 dark:bg-slate-800 dark:text-slate-100"
              aria-label="Active organization"
            >
              {orgs.map((org) => (
                <option key={org.id} value={org.id}>
                  {org.name} ({org.role})
                </option>
              ))}
            </select>
          ) : orgsLoading ? (
            <span className="text-sm text-slate-500 dark:text-slate-400">
              Loading organizations…
            </span>
          ) : (
            <Link
              to="/"
              className="inline-flex items-center gap-1.5 rounded-md border border-indigo-200 bg-indigo-50 px-2.5 py-1 text-xs font-medium text-indigo-700 hover:bg-indigo-100 dark:border-indigo-900 dark:bg-indigo-950/60 dark:text-indigo-300"
            >
              <Plus className="h-3.5 w-3.5" />
              Create Organization
            </Link>
          )}
        </div>
      </div>

      <div className="flex items-center gap-2">
        <button
          onClick={onOpenCommandBar}
          className="hidden sm:flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-1.5 text-xs text-slate-500 hover:border-slate-300 hover:text-slate-700 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-400 dark:hover:text-slate-200"
        >
          <Search className="h-3.5 w-3.5" />
          <span>Command Bar</span>
          <kbd className="rounded bg-white px-1.5 py-0.5 text-[10px] font-semibold text-slate-500 shadow-sm dark:bg-slate-900">
            Ctrl K
          </kbd>
        </button>

        <button
          onClick={toggleTheme}
          className="rounded-lg p-2 text-slate-500 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-slate-800"
          aria-label="Toggle theme"
        >
          {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
        </button>

        <div className="hidden md:flex flex-col items-end px-2">
          <span className="text-xs font-medium text-slate-800 dark:text-slate-200">
            {profile?.full_name || user?.email}
          </span>
          <span className="text-[11px] text-slate-500 dark:text-slate-400">
            {user?.email}
          </span>
        </div>

        <button
          onClick={signOut}
          className="flex items-center gap-1.5 rounded-lg border border-slate-200 px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100 dark:border-slate-700 dark:text-slate-300 dark:hover:bg-slate-800"
        >
          <LogOut className="h-3.5 w-3.5" />
          <span className="hidden sm:inline">Sign out</span>
        </button>
      </div>
    </header>
  );
}
