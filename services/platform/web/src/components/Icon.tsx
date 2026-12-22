import {
  Activity, Bot, BookOpen, Boxes, Building2, Database, FileText, Gauge, GitBranch, Home, LayoutDashboard,
  Network, ScrollText, Server, ShieldCheck, Sparkles, Workflow, type LucideIcon,
} from "lucide-react";

// 메뉴 아이콘 이름(서버 메뉴 설정) → 아이콘
const ICONS: Record<string, LucideIcon> = {
  home: Home, bot: Bot, network: Network, sparkles: Sparkles, shield: ShieldCheck, gauge: Gauge, book: BookOpen,
  workflow: Workflow, database: Database, boxes: Boxes, branch: GitBranch, file: FileText, building: Building2,
  server: Server, activity: Activity, dashboard: LayoutDashboard, scroll: ScrollText,
};

export function Icon({ name, className }: { name: string; className?: string }) {
  const C = ICONS[name] ?? LayoutDashboard;
  return <C className={className} />;
}
