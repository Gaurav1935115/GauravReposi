"use client";

import { PERIODS } from "@/lib/navigation";
import { useSession } from "@/lib/session";

export function TopBar() {
  const { me, brand, setBrandSlug, period, setPeriod, logout } = useSession();
  const brands = me?.brands ?? [];
  return (
    <header className="flex items-center gap-3 border-b border-slate-200 bg-white px-6 py-3">
      <label className="text-sm">
        <span className="sr-only">Brand</span>
        <select
          className="rounded border border-slate-300 px-2 py-1 text-sm"
          value={brand?.slug ?? "all"}
          onChange={(e) => setBrandSlug(e.target.value)}
          disabled={brands.length < 2}
        >
          {brands.length > 1 && <option value="all">All brands</option>}
          {brands.map((b) => (
            <option key={b.slug} value={b.slug}>{b.name}</option>
          ))}
        </select>
      </label>
      <label className="text-sm">
        <span className="sr-only">Period</span>
        <select className="rounded border border-slate-300 px-2 py-1 text-sm" value={period}
          onChange={(e) => setPeriod(e.target.value)}>
          {PERIODS.map((p) => (
            <option key={p.key} value={p.key}>{p.label}</option>
          ))}
        </select>
      </label>
      <input type="search" placeholder="Search" className="ml-auto w-64 rounded border border-slate-300 px-2 py-1 text-sm" />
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
