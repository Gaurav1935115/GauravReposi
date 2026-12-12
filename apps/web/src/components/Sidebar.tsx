"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import type { LucideIcon } from "lucide-react";
import {
  BarChart3, BookOpen, Bot, FileText, Filter, HeartHandshake, LayoutDashboard, Lightbulb, Link2,
  ListChecks, Megaphone, Palette, PenLine, Plug, Search, Settings, Sparkles, Swords, Workflow,
} from "lucide-react";
import { CURRENT_PHASE, isActive, NAV } from "@/lib/navigation";
import { useSession } from "@/lib/session";

/** One icon per menu item, keyed by its path. */
const ICONS: Record<string, LucideIcon> = {
  "/": LayoutDashboard,
  "/actions": ListChecks,
  "/performance": Megaphone,
  "/website": BarChart3,
  "/seo": Search,
  "/ai-visibility": Sparkles,
  "/content": PenLine,
  "/backlinks": Link2,
  "/competitors": Swords,
  "/creative": Palette,
  "/customers": HeartHandshake,
  "/conversion": Filter,
  "/opportunities": Lightbulb,
  "/workflows": Workflow,
  "/reports": FileText,
  "/knowledge": BookOpen,
  "/integrations": Plug,
  "/agents": Bot,
  "/admin": Settings,
};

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
  const pathname = usePathname() ?? "/";
  return (
    <nav aria-label="Main" className="w-64 shrink-0 border-r border-slate-200 bg-white p-3">
      <div className="px-2 pb-3 text-lg font-semibold">Marketing OS</div>
      <BrandTabs />
      <ul className="space-y-0.5">
        {NAV.map((item) => {
          const available = item.phase <= CURRENT_PHASE;
          const active = available && isActive(item.href, pathname);
          const Icon = ICONS[item.href] ?? LayoutDashboard;
          return (
            <li key={item.href}>
              {available ? (
                <Link href={item.href} aria-current={active ? "page" : undefined}
                  className={`flex items-center gap-2.5 rounded border-l-2 px-2 py-1.5 text-sm ${active ? "border-blue-600 bg-blue-50 font-medium text-blue-700" : "border-transparent text-slate-700 hover:bg-slate-100"}`}>
                  <Icon aria-hidden="true" className={`h-4 w-4 shrink-0 ${active ? "text-blue-600" : "text-slate-500"}`} strokeWidth={1.75} />
                  {item.label}
                </Link>
              ) : (
                <span className="flex items-center gap-2.5 border-l-2 border-transparent px-2 py-1.5 text-sm text-slate-400">
                  <Icon aria-hidden="true" className="h-4 w-4 shrink-0" strokeWidth={1.75} />
                  <span className="flex-1">{item.label}</span>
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
