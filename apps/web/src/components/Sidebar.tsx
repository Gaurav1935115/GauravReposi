import Link from "next/link";
import { CURRENT_PHASE, NAV } from "@/lib/navigation";

export function Sidebar() {
  return (
    <nav aria-label="Main" className="w-64 shrink-0 border-r border-slate-200 bg-white p-3">
      <div className="px-2 pb-4 text-lg font-semibold">Marketing OS</div>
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
