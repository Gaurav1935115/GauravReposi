"use client";

import Link from "next/link";
import { CURRENT_PHASE, NAV } from "@/lib/navigation";
import { useSession } from "@/lib/session";

/** Brand switcher as tabs: applies to every page (All brands shows each brand side by side). */
function BrandTabs() {
  const { me, brand, setBrandSlug } = useSession();
  const brands = me?.brands ?? [];
  if (brands.length === 0) return null;
  const tabs = brands.length > 1 ? [{ slug: "all", name: "All" }, ...brands] : brands;
  const current = brand?.slug ?? "all";
  return (
    <div role="tablist" aria-label="Brand" className="mb-4 flex rounded-lg bg-slate-100 p-0.5 text-sm">
      {tabs.map((b) => (
        <button key={b.slug} type="button" role="tab" aria-selected={current === b.slug} onClick={() => setBrandSlug(b.slug)}
          className={`flex-auto whitespace-nowrap rounded-md px-2 py-1 ${current === b.slug ? "bg-white font-medium text-slate-900 shadow-sm" : "text-slate-600 hover:text-slate-900"}`}>
          {b.name}
        </button>
      ))}
    </div>
  );
}

export function Sidebar() {
  return (
    <nav aria-label="Main" className="w-64 shrink-0 border-r border-slate-200 bg-white p-3">
      <div className="px-2 pb-3 text-lg font-semibold">Marketing OS</div>
      <BrandTabs />
      <ul className="space-y-0.5">
        {NAV.map((item) => {
          const available = item.phase <= CURRENT_PHASE;
          return (
            <li key={item.href}>
              {available ? (
                <Link href={item.href} className="block rounded px-2 py-1.5 text-sm hover:bg-slate-100">
                  {item.label}
                </Link>
              ) : (
                <span className="flex items-center justify-between px-2 py-1.5 text-sm text-slate-400">
                  {item.label}
                  <span className="text-[10px] uppercase">Phase {item.phase}</span>
                </span>
              )}
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
