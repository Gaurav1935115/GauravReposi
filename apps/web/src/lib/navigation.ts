export type NavItem = { href: string; label: string; phase: 1 | 2 | 3 | 4 | 5 };

/** Main navigation (PRD §26). Items beyond the current phase render as "coming soon". */
export const NAV: NavItem[] = [
  { href: "/", label: "Executive Dashboard", phase: 1 },
  { href: "/actions", label: "Action Centre", phase: 1 },
  { href: "/performance", label: "Performance Marketing", phase: 1 }, // Merchant Center first; ads views in Phase 3
  { href: "/website", label: "Website Analytics", phase: 1 }, // GA4 export: channels, landing pages, funnel
  { href: "/seo", label: "SEO Intelligence", phase: 1 }, // keyword rankings first; the rest in Phase 2
  { href: "/ai-visibility", label: "AI Visibility", phase: 1 },
  { href: "/content", label: "Content Studio", phase: 1 }, // briefs, drafts, checks and approval; translation and Shopify drafts later
  { href: "/backlinks", label: "Backlink Intelligence", phase: 1 },
  { href: "/competitors", label: "Competitor Intelligence", phase: 1 }, // search competitors first; price watch later
  { href: "/creative", label: "Creative Studio", phase: 1 }, // search ad library and copy first; images and Meta later
  { href: "/customers", label: "Customer Marketing", phase: 4 },
  { href: "/conversion", label: "Conversion Intelligence", phase: 1 }, // order reconciliation first
  { href: "/opportunities", label: "Opportunities", phase: 1 }, // organic growth queue first; paid sources later
  { href: "/workflows", label: "Automation Workflows", phase: 5 },
  { href: "/reports", label: "Reports", phase: 1 },
  { href: "/knowledge", label: "Knowledge Base", phase: 1 }, // product facts and approved entries first; search for AI in Phase 2
  { href: "/integrations", label: "Integrations", phase: 1 },
  { href: "/agents", label: "Agent Management", phase: 5 },
  { href: "/admin", label: "Administration", phase: 1 },
];

export const CURRENT_PHASE = 1;

export const BRANDS = [
  { slug: "all", name: "All brands" },
  { slug: "matrix", name: "Matrix" },
  { slug: "etravelsim", name: "ETravelSim" },
] as const;

export const PERIODS = [
  { key: "today", label: "Today vs yesterday" },
  { key: "last_7", label: "Last 7 days" },
  { key: "last_30", label: "Last 30 days" },
  { key: "mtd", label: "Month to date" },
  { key: "prev_month", label: "Previous month" },
  { key: "qtd", label: "Quarter to date" },
  { key: "ytd", label: "Year to date" },
  { key: "sply", label: "Same period last year" },
  { key: "custom", label: "Custom range" },
] as const;

/** The nav item a path belongs to: "/" only on the dashboard itself, others also on their sub-paths. */
export function isActive(href: string, pathname: string): boolean {
  if (href === "/") return pathname === "/";
  return pathname === href || pathname.startsWith(`${href}/`);
}
