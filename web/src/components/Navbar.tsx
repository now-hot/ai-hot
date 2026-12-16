"use client";

import { useEffect, useState } from "react";
import { PageLink as Link, usePageNavigation } from "@/components/PageNavigation";
import { usePathname } from "next/navigation";
import { Activity, LogOut, Search, Settings2, Sparkles } from "lucide-react";
import { ThemeToggle } from "@/components/ThemeToggle";
import { CommandPalette } from "@/components/CommandPalette";
import { PUBLIC_SITE } from "@/lib/api";

const adminMode = process.env.NEXT_PUBLIC_ADMIN_MODE === "true";

const PRIMARY_NAV = [
  { href: "/", label: "今日情报" },
  { href: "/repos", label: "开源热榜" },
  { href: "/discourse", label: "社区热议" },
  { href: "/graph", label: "主题与图谱" },
  { href: "/digest", label: "简报" },
  { href: "/studio", label: "发帖工坊" },
  { href: "/agent", label: "Agent 接入" },
];

export function Navbar() {
  const pathname = usePathname();
  const { destination } = usePageNavigation();
  const [cmdOpen, setCmdOpen] = useState(false);
  const [loggingOut, setLoggingOut] = useState(false);
  const loginPage = adminMode && pathname === "/login";

  useEffect(() => {
    if (loginPage) return;
    function onKeyDown(e: KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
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
          <div className="flex flex-wrap items-center gap-x-1 sm:gap-x-5 lg:h-[71px] lg:flex-nowrap xl:gap-x-10">
            <Link href="/" className="flex h-14 shrink-0 items-center gap-2.5 max-[359px]:gap-1.5" aria-label={adminMode ? "AI HOT 管理员首页" : "AI HOT"}>
              <svg viewBox="0 0 36 36" aria-hidden="true" className="h-8 w-8 text-accent max-[359px]:h-7 max-[359px]:w-7 sm:h-9 sm:w-9">
                <rect width="36" height="36" rx="11" fill="currentColor" />
                <path fill="white" d="M18.6 4.8c1.4 6-6.7 8.6-5.8 14.5-1.7-1.3-2.6-3.4-2.7-5.4C4.8 22.8 10.6 31 18 31s12.3-6.7 9.5-14.4c-.4 2.2-1.6 3.9-3 4.9 1.7-6.1-.6-12.3-5.9-16.7Z" />
                <path fill="currentColor" d="M19.4 17.7c.3 3.4-4.1 5.3-4.1 8.6a3.6 3.6 0 0 0 7.2 0c0-3.5-1.1-5.6-3.1-8.6Z" />
              </svg>
              <span className="brand-type whitespace-nowrap text-[21px] leading-none text-ink max-[359px]:text-[18px] sm:text-[24px]">AI HOT</span>
              {adminMode && <span className="text-xs font-medium text-accent-fg">管理</span>}
            </Link>
            <nav aria-label="主导航" className="order-last flex h-11 min-w-0 basis-full items-stretch justify-between gap-2 overflow-x-auto sm:justify-start sm:gap-5 [scrollbar-width:none] lg:order-none lg:h-full lg:basis-auto xl:gap-7">
              {PRIMARY_NAV.map(({ href, label }) => {
                const active = href === "/"
                  ? destination === "/" || destination.startsWith("/events/")
                  : href === "/graph"
                    ? destination.startsWith("/graph") || destination.startsWith("/entities/")
                    : destination.startsWith(href);
                return (
                  <Link
                    key={href}
                    href={href}
                    aria-label={label}
                    aria-current={active ? "page" : undefined}
                    className={`flex shrink-0 items-center border-b-2 text-sm transition-colors ${active ? "border-accent font-semibold text-accent-fg" : "border-transparent font-medium text-ink-2 hover:text-accent-fg"}`}
                  >
                    <span className="sm:hidden">{href === "/agent" ? "接入" : href === "/graph" ? "主题" : href === "/studio" ? "工坊" : label.slice(0, 2)}</span><span className="hidden sm:block">{label}</span>
                  </Link>
                );
              })}
            </nav>
            <div className="ml-auto flex shrink-0 items-center gap-0.5 max-[359px]:gap-0 sm:gap-2 max-[359px]:[&_.tool-button]:w-8">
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
