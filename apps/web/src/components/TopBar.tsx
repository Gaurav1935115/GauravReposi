"use client";

import { useSession } from "@/lib/session";
import { ThemeToggle } from "./ThemeToggle";

export function TopBar() {
  const { me, logout } = useSession();
  return (
    <header className="flex items-center gap-3 border-b border-slate-200 bg-white px-6 py-3">
      <input type="search" placeholder="Search" className="ml-auto w-64 rounded border border-slate-300 px-2 py-1 text-sm" />
      <ThemeToggle />
      <button type="button" aria-label="Notifications" className="rounded px-2 py-1 text-sm hover:bg-slate-100">🔔</button>
      {me && (
        <div className="flex items-center gap-2 text-sm text-slate-600">
          <span>{me.name || me.email}</span>
          <button type="button" onClick={() => void logout()} className="rounded border border-slate-300 px-2 py-1 hover:bg-slate-100">
            Sign out
          </button>
        </div>
      )}
    </header>
  );
}
