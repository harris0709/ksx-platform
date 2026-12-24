import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuPortal, DropdownMenuSeparator, DropdownMenuTrigger } from "@radix-ui/react-dropdown-menu";
import { AnimatePresence, motion } from "framer-motion";
import { ChevronsLeft, LogOut, Menu as MenuIcon, UserRound } from "lucide-react";
import { useState, type ReactNode } from "react";
import { NavLink, useLocation } from "react-router-dom";
import { logout } from "@/lib/auth";
import { useSession } from "@/lib/session";
import { cn, soonTip } from "@/lib/utils";
import { Icon } from "./Icon";
import { Logo } from "./Logo";
import { ThemeToggle } from "./ThemeToggle";
import { Badge } from "./ui/badge";
import { Button } from "./ui/button";

export function Layout({ children }: { children: ReactNode }) {
  const s = useSession();
  const loc = useLocation();
  const [collapsed, setCollapsed] = useState(false);
  const [mobile, setMobile] = useState(false);
  if (s.state !== "ready") return null;
  const { me, config } = s;
  const current = me.menu.flatMap((g) => g.items).find((i) => i.path === loc.pathname);

  const nav = (
    <nav className="flex flex-1 flex-col gap-5 overflow-y-auto px-3 pb-4">
      {me.menu.map((g) => (
        <div key={g.id}>
          {!collapsed && <div className="mb-1.5 px-3 text-[11px] font-semibold uppercase tracking-wider text-muted-fg/80">{g.label}</div>}
          <div className="flex flex-col gap-0.5">
            {g.items.map((it) => (
              <NavLink
                key={it.id}
                to={it.path}
                end
                onClick={() => setMobile(false)}
                title={collapsed ? it.label : undefined}
                className={({ isActive }) =>
                  cn(
                    "group relative flex items-center gap-3 rounded-xl px-3 py-2 text-sm transition-colors",
                    isActive ? "text-fg" : "text-muted-fg hover:bg-muted hover:text-fg",
                    collapsed && "justify-center px-0",
                  )
                }
              >
                {({ isActive }) => (
                  <>
                    {isActive && (
                      <motion.span
                        layoutId="nav-active"
                        className="absolute inset-0 rounded-xl bg-gradient-to-r from-brand-500/15 to-accent-500/10 ring-1 ring-brand-500/20"
                        transition={{ type: "spring", stiffness: 500, damping: 40 }}
                      />
                    )}
                    <Icon name={it.icon} className={cn("relative size-[18px] shrink-0", isActive && "text-brand-500")} />
                    {!collapsed && <span className="relative flex-1 truncate">{it.label}</span>}
                    {!collapsed && !it.ready && (
                      <span className="relative rounded-full bg-muted px-1.5 py-0.5 text-[10px] text-muted-fg" title={soonTip(it.phase)}>
                        준비 중
                      </span>
                    )}
                  </>
                )}
              </NavLink>
            ))}
          </div>
        </div>
      ))}
    </nav>
  );

  const sidebar = (
    <div className="flex h-full flex-col">
      <div className={cn("flex h-16 items-center gap-3 px-5", collapsed && "justify-center px-0")}>
        <Logo size={30} />
        {!collapsed && (
          <div className="leading-tight">
            <div className="text-sm font-semibold">{config.product}</div>
            <div className="text-[11px] text-muted-fg">{config.enterprise || me.scope.enterprise}</div>
          </div>
        )}
      </div>
      {nav}
      <div className={cn("border-t border-border p-3", collapsed && "flex justify-center")}>
        <Button variant="ghost" size={collapsed ? "icon" : "sm"} className="hidden w-full justify-start md:flex" onClick={() => setCollapsed(!collapsed)}>
          <ChevronsLeft className={cn("transition-transform", collapsed && "rotate-180")} />
          {!collapsed && "접기"}
        </Button>
      </div>
    </div>
  );

  return (
    <div className="aurora flex h-full">
      <aside className={cn("glass relative z-20 hidden shrink-0 border-y-0 border-l-0 transition-[width] duration-300 md:block", collapsed ? "w-[72px]" : "w-64")}>
        {sidebar}
      </aside>
      <AnimatePresence>
        {mobile && (
          <>
            <motion.div className="fixed inset-0 z-30 bg-black/40 md:hidden" initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} onClick={() => setMobile(false)} />
            <motion.aside className="glass fixed inset-y-0 left-0 z-40 w-64 md:hidden" initial={{ x: -280 }} animate={{ x: 0 }} exit={{ x: -280 }}>
              {sidebar}
            </motion.aside>
          </>
        )}
      </AnimatePresence>
      <div className="relative z-10 flex min-w-0 flex-1 flex-col">
        <header className="flex h-16 shrink-0 items-center gap-3 border-b border-border px-4 backdrop-blur-xl md:px-8">
          <Button variant="ghost" size="icon" className="md:hidden" aria-label="메뉴" onClick={() => setMobile(true)}>
            <MenuIcon />
          </Button>
          <div className="min-w-0 flex-1">
            <div className="truncate text-[15px] font-semibold">{current?.label ?? ""}</div>
          </div>
          <Badge tone="brand" className="hidden sm:inline-flex">
            {me.scope.enterprise} · {me.scope.site} · {me.scope.plants.join(", ")}
          </Badge>
          <ThemeToggle />
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <button className="flex items-center gap-2 rounded-full p-1 pr-3 text-sm hover:bg-muted" aria-label="사용자 메뉴">
                <span className="flex size-8 items-center justify-center rounded-full bg-gradient-to-br from-brand-500 to-accent-500 text-white">
                  <UserRound className="size-4" />
                </span>
                <span className="hidden sm:inline">{me.name}</span>
              </button>
            </DropdownMenuTrigger>
            {/* 본문 카드(애니메이션 층) 위로 — 문서 맨 위 층에 그린다(PC 확인: 로그아웃 메뉴가 카드에 가림) */}
            <DropdownMenuPortal>
            <DropdownMenuContent align="end" sideOffset={8} className="z-[100] min-w-56 rounded-xl border border-border bg-[var(--bg)] p-1.5 shadow-2xl">
              <DropdownMenuLabel className="px-2.5 py-2">
                <div className="text-sm font-semibold">{me.name}</div>
                <div className="mt-1 flex flex-wrap gap-1">
                  {me.roles
                    .filter((r) => !r.startsWith("default-roles") && !["offline_access", "uma_authorization"].includes(r))
                    .map((r) => (
                      <Badge key={r}>{r}</Badge>
                    ))}
                </div>
              </DropdownMenuLabel>
              <DropdownMenuSeparator className="my-1 h-px bg-border" />
              <DropdownMenuItem onSelect={() => logout()} className="flex cursor-pointer items-center gap-2 rounded-lg px-2.5 py-2 text-sm outline-none hover:bg-muted focus:bg-muted">
                <LogOut className="size-4" /> 로그아웃
              </DropdownMenuItem>
            </DropdownMenuContent>
            </DropdownMenuPortal>
          </DropdownMenu>
        </header>
        <main className="flex-1 overflow-y-auto">
          <motion.div key={loc.pathname} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.25 }} className={cn("mx-auto p-4 md:p-8", loc.pathname === "/explore" || loc.pathname === "/agent" ? "max-w-[1840px]" : "max-w-7xl")}>
            {children}
          </motion.div>
        </main>
      </div>
    </div>
  );
}
