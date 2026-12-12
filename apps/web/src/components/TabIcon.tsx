import type { LucideIcon } from "lucide-react";
import {
  AlertTriangle, Anchor, BadgeCheck, Bot, BookA, ClipboardList, FileSearch, FileText, Globe2, GraduationCap,
  History, KeyRound, Layers, LayoutGrid, Link2, Link2Off, Megaphone, MessageSquareQuote, MonitorSmartphone,
  Package, PenLine, Search, Settings, ShieldCheck, ShoppingBag, Sparkles, Store, Swords, Target, TextSearch,
  TrendingDown, TrendingUp, Trophy, Crosshair, Radar, Users, Route, Shuffle, BarChart3, Flag, LogIn, Heading, AlignLeft, Library, Wand2,
} from "lucide-react";

/** One icon per sub-tab, keyed by the tab's key. The same key means the same thing on every page. */
const ICONS: Record<string, LucideIcon> = {
  overview: LayoutGrid,
  // channels and traffic
  channels: Shuffle,
  sources: Route,
  campaigns: Megaphone,
  landing_pages: LogIn,
  devices: MonitorSmartphone,
  countries: Globe2,
  audience: Users,
  engines: Bot,
  traffic: TrendingUp,
  answers: MessageSquareQuote,
  sales: ShoppingBag,
  ga4: BarChart3,
  // search
  search: Search,
  rankings: Trophy,
  opportunities: Target,
  queries: TextSearch,
  pages: FileSearch,
  // ads and merchant
  ads: Megaphone,
  merchant: Store,
  ad_groups: Layers,
  keywords: KeyRound,
  terms: Search,
  issues: AlertTriangle,
  products: Package,
  performance: TrendingUp,
  // creative
  library: Library,
  headlines: Heading,
  descriptions: AlignLeft,
  copy: Wand2,
  // backlinks
  gap: Link2Off,
  // competitors
  keyword_gap: Crosshair,
  behind: TrendingDown,
  suggestions: Radar,
  sites: Link2,
  anchors: Anchor,
  settings: Settings,
  // content
  brief: ClipboardList,
  draft: PenLine,
  checks: ShieldCheck,
  history: History,
  // knowledge base
  brand_guideline: Sparkles,
  policy: FileText,
  claim: BadgeCheck,
  glossary: BookA,
  competitor: Swords,
  learning: GraduationCap,
};

/** Small icon shown before a sub-tab's label; nothing for an unknown key. */
export function TabIcon({ name }: { name: string }) {
  const Icon = ICONS[name] ?? (name ? Flag : null);
  if (!Icon) return null;
  return <Icon aria-hidden="true" className="h-3.5 w-3.5 shrink-0" strokeWidth={1.75} />;
}
