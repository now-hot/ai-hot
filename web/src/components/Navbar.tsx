"use client";

import { useEffect, useRef, useState } from "react";
import { PageLink as Link, usePageNavigation } from "@/components/PageNavigation";
import { usePathname } from "next/navigation";
import {
  Activity, ChartNoAxesColumn, ChevronDown, Compass, GitBranch, LogOut, MessageSquareText,
  Network, Orbit, Plug, Radio, Search, Settings2, Sparkles,
} from "lucide-react";
import { ThemeToggle } from "@/components/ThemeToggle";
import { CommandPalette } from "@/components/CommandPalette";
import { PUBLIC_SITE } from "@/lib/api";

const adminMode = process.env.NEXT_PUBLIC_ADMIN_MODE === "true";

type NavItem =
  | { id: string; label: string; links: { href: string; label: string; icon: typeof Radio }[]; href?: undefined; badge?: undefined }
  | { href: string; label: string; badge?: string; id?: undefined; links?: undefined };

const PRIMARY_NAV: NavItem[] = [
  {
    id: "intelligence", label: "情报",
    links: [
      { href: "/", label: "今日情报", icon: Radio },
      { href: "/topics", label: "专题追踪", icon: Compass },
      { href: "/discourse", label: "社区热议", icon: MessageSquareText },
      { href: "/graph", label: "主题与图谱", icon: Network },
    ],
  },
  { href: "/express", label: "AI 速递", badge: "NEW" },
  { href: "/digest", label: "AI 日报" },
  { href: "/insights", label: "深度解读" },
  {
    id: "rankings", label: "榜单",
    links: [
      { href: "/rankings", label: "AI 排行榜", icon: ChartNoAxesColumn },
      { href: "/repos", label: "开源热榜", icon: GitBranch },
    ],
  },
  {
    id: "ecosystem", label: "产品生态",
    links: [{ href: "/muse", label: "Muse", icon: Orbit }],
  },
  { href: "/studio", label: "发帖工坊" },
];

export function Navbar() {
  const pathname = usePathname();
  const { destination } = usePageNavigation();
  const [cmdOpen, setCmdOpen] = useState(false);
  const [openGroup, setOpenGroup] = useState<string | null>(null);
  const nav = useRef<HTMLDivElement>(null);
  const [loggingOut, setLoggingOut] = useState(false);
  const loginPage = adminMode && pathname === "/login";
  const activeHref = destination.startsWith("/events/") ? "/"
    : destination.startsWith("/insights/") ? "/insights"
    : destination.startsWith("/topics/") || destination.startsWith("/entities/") ? "/topics"
    : "/" + destination.split("/")[1];
  const openMobileGroup = PRIMARY_NAV.find(
    (entry): entry is Extract<NavItem, { id: string }> => Boolean(entry.links && entry.id === openGroup),
  );

  useEffect(() => { setOpenGroup(null); }, [pathname]);

  useEffect(() => {
    if (!openGroup) return;
    function dismiss(e: Event) {
      if (!nav.current?.contains(e.target as Node)) setOpenGroup(null);
    }
    function escape(e: KeyboardEvent) {
      if (e.key !== "Escape") return;
      nav.current?.querySelector<HTMLButtonElement>('button[aria-expanded="true"]')?.focus();
      setOpenGroup(null);
    }
    document.addEventListener("pointerdown", dismiss, true);
    document.addEventListener("focusin", dismiss);
    document.addEventListener("keydown", escape);
    return () => {
      document.removeEventListener("pointerdown", dismiss, true);
      document.removeEventListener("focusin", dismiss);
      document.removeEventListener("keydown", escape);
    };
  }, [openGroup]);

  useEffect(() => {
    if (loginPage) return;
    function onKeyDown(e: KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setOpenGroup(null);
        setCmdOpen((v) => !v);
      }
    }
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [loginPage]);

  if (loginPage) return null;

  async function logout() {
    setLoggingOut(true);
    try {
      const res = await fetch("/admin/auth/logout", { method: "POST" });
      if (res.status === 204 || res.status === 401) {
        window.location.replace("/admin/login");
        return;
      }
    } catch {
      // A network failure does not revoke the session.
    }
    setLoggingOut(false);
    window.alert("未能退出登录，请检查网络后重试。");
  }

  return (
    <>
      <a href="#main-content" className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded-lg focus:bg-accent focus:p-3 focus:text-white">跳到主要内容</a>
      <header className="sticky top-0 z-40 border-b border-line bg-surface/95 backdrop-blur-xl">
        <div className="site-width">
          <div className="flex flex-wrap items-center gap-x-1 sm:gap-x-4 lg:h-[71px] lg:flex-nowrap lg:gap-x-3 xl:gap-x-8">
            <Link href="/" className="flex h-14 shrink-0 items-center gap-2.5 max-[359px]:gap-1.5" aria-label={adminMode ? "AI HOT 管理员首页" : "AI HOT"}>
              <svg viewBox="0 0 36 36" aria-hidden="true" className="h-8 w-8 text-accent max-[359px]:h-7 max-[359px]:w-7 sm:h-9 sm:w-9">
                <rect width="36" height="36" rx="11" fill="currentColor" />
                <path fill="white" d="M18.6 4.8c1.4 6-6.7 8.6-5.8 14.5-1.7-1.3-2.6-3.4-2.7-5.4C4.8 22.8 10.6 31 18 31s12.3-6.7 9.5-14.4c-.4 2.2-1.6 3.9-3 4.9 1.7-6.1-.6-12.3-5.9-16.7Z" />
                <path fill="currentColor" d="M19.4 17.7c.3 3.4-4.1 5.3-4.1 8.6a3.6 3.6 0 0 0 7.2 0c0-3.5-1.1-5.6-3.1-8.6Z" />
              </svg>
              <span className="brand-type whitespace-nowrap text-[21px] leading-none text-ink max-[359px]:text-[18px] sm:text-[24px]">AI HOT</span>
              {adminMode && <span className="text-xs font-medium text-accent-fg max-[389px]:hidden">管理</span>}
            </Link>
            <div ref={nav} className="relative order-last min-w-0 basis-full lg:order-none lg:h-full lg:basis-auto">
              <nav aria-label="主导航" className="flex h-11 min-w-0 items-stretch justify-between gap-2.5 overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden sm:justify-start sm:gap-4 lg:h-full lg:gap-3 lg:overflow-visible xl:gap-5">
                {PRIMARY_NAV.map((entry) => {
                  const active = entry.links ? entry.links.some(link => link.href === activeHref) : entry.href === activeHref;
                  const style = `flex h-full shrink-0 items-center gap-0.5 whitespace-nowrap border-b-2 text-sm transition-colors max-[359px]:text-[13px] sm:gap-1.5 ${active ? "border-accent font-semibold text-accent-fg" : "border-transparent font-medium text-ink-2 hover:text-accent-fg aria-expanded:text-accent-fg"}`;
                  if (!entry.links) return (
                    <Link key={entry.href} href={entry.href} className={style} aria-current={active ? "page" : undefined}
                      onClick={() => setOpenGroup(null)}>
                      {entry.label}
                      {entry.badge && (
                        <span className="ml-0.5 hidden rounded bg-accent-soft px-1 py-0.5 text-[10px] font-bold leading-none text-accent-fg xl:inline">
                          {entry.badge}
                        </span>
                      )}
                    </Link>
                  );
                  const { id, label, links } = entry;
                  const expanded = openGroup === id;
                  return (
                    <div key={id} className="relative shrink-0">
                      <button type="button" className={style} aria-expanded={expanded} aria-controls={`nav-${id}`}
                        onClick={() => setOpenGroup(expanded ? null : id)}>
                        {label}
                        <ChevronDown size={14} aria-hidden="true" className={`transition-transform ${expanded ? "rotate-180" : ""}`} />
                      </button>
                      {expanded && (
                        <div id={`nav-${id}`}
                          className="absolute left-0 top-full z-50 mt-1.5 hidden w-44 rounded-xl border border-line bg-surface p-1.5 shadow-elevated lg:block">
                          {links.map(({ href, label: itemLabel, icon: Icon }) => (
                            <Link key={href} href={href} aria-current={activeHref === href ? "page" : undefined}
                              onClick={() => setOpenGroup(null)}
                              className="flex min-h-11 items-center gap-3 rounded-lg px-3 text-sm text-ink-2 transition-colors hover:bg-subtle hover:text-ink aria-[current=page]:bg-accent-soft aria-[current=page]:font-semibold aria-[current=page]:text-accent-fg sm:min-h-10">
                              <Icon size={16} aria-hidden="true" />{itemLabel}
                            </Link>
                          ))}
                        </div>
                      )}
                    </div>
                  );
                })}
              </nav>
              {openMobileGroup && (
                <div aria-label={`${openMobileGroup.label}菜单`}
                  className="absolute inset-x-0 top-full z-50 mt-1 rounded-xl border border-line bg-surface p-1.5 shadow-elevated lg:hidden">
                  {openMobileGroup.links.map(({ href, label: itemLabel, icon: Icon }) => (
                    <Link key={href} href={href} aria-current={activeHref === href ? "page" : undefined}
                      onClick={() => setOpenGroup(null)}
                      className="flex min-h-11 items-center gap-3 rounded-lg px-3 text-sm text-ink-2 transition-colors hover:bg-subtle hover:text-ink aria-[current=page]:bg-accent-soft aria-[current=page]:font-semibold aria-[current=page]:text-accent-fg">
                      <Icon size={16} aria-hidden="true" />{itemLabel}
                    </Link>
                  ))}
                </div>
              )}
            </div>
            <div className="ml-auto flex shrink-0 items-center gap-0.5 max-[359px]:gap-0 sm:gap-2 max-sm:[&_.tool-button]:w-8">
              <Link href="/agent" aria-label="Agent 接入" title="Agent 接入" aria-current={activeHref === "/agent" ? "page" : undefined}
                className="tool-button text-[13px] font-medium aria-[current=page]:bg-accent-soft aria-[current=page]:text-accent-fg sm:w-auto sm:gap-1.5 sm:px-2.5">
                <Plug size={16} aria-hidden="true" /><span className="hidden sm:inline">Agent 接入</span>
              </Link>
              <button type="button" onClick={() => setCmdOpen(true)} aria-keyshortcuts="Control+k Meta+k"
                className="tool-button xl:mr-1 xl:w-48 xl:justify-start xl:gap-2 xl:border xl:border-line xl:bg-subtle xl:px-2.5 xl:text-ink-3"
                aria-label="全局搜索" title="全局搜索">
                <Search size={17} />
                <span className="hidden text-[13px] xl:inline">全站搜索</span>
                <kbd className="ml-auto hidden rounded border border-line bg-surface px-1.5 py-0.5 text-[11px] xl:inline">Ctrl K</kbd>
              </button>
              {!PUBLIC_SITE && (
                <Link href="/sources" className="tool-button" title="信源监控" aria-label="信源监控"><Activity size={18} /></Link>
              )}
              <ThemeToggle />
              <Link href="/settings" title={PUBLIC_SITE ? "个人 AI" : "AI 与知拾设置"} aria-label={PUBLIC_SITE ? "个人 AI" : "AI 与知拾设置"}
                className={PUBLIC_SITE ? "ml-1 inline-flex h-9 items-center justify-center gap-1.5 rounded-lg bg-accent px-3 text-[13px] font-semibold text-white shadow-action transition hover:brightness-95 sm:px-4" : "tool-button"}>
                {PUBLIC_SITE ? <><Sparkles size={15} /><span className="max-[359px]:hidden">个人 AI</span></> : <Settings2 size={18} />}
              </Link>
              {adminMode && (
                <button type="button" onClick={logout} disabled={loggingOut} title="退出登录" aria-label="退出登录" className="tool-button disabled:opacity-50">
                  <LogOut size={17} />
                </button>
              )}
            </div>
          </div>
        </div>
      </header>

      {cmdOpen && <CommandPalette onClose={() => setCmdOpen(false)} />}
    </>
  );
}
