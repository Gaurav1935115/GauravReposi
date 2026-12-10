import { BRANDS, PERIODS } from "@/lib/navigation";

export function TopBar() {
  return (
    <header className="flex items-center gap-3 border-b border-slate-200 bg-white px-6 py-3">
      <label className="text-sm">
        <span className="sr-only">Brand</span>
        <select className="rounded border border-slate-300 px-2 py-1 text-sm" defaultValue="all">
          {BRANDS.map((b) => (
            <option key={b.slug} value={b.slug}>{b.name}</option>
          ))}
        </select>
      </label>
      <label className="text-sm">
        <span className="sr-only">Period</span>
        <select className="rounded border border-slate-300 px-2 py-1 text-sm" defaultValue="last_30">
          {PERIODS.map((p) => (
            <option key={p.key} value={p.key}>{p.label}</option>
          ))}
        </select>
      </label>
      <input type="search" placeholder="Search" className="ml-auto w-64 rounded border border-slate-300 px-2 py-1 text-sm" />
      <button type="button" aria-label="Notifications" className="rounded px-2 py-1 text-sm hover:bg-slate-100">🔔</button>
    </header>
  );
}
