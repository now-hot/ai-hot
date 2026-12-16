"use client";

import { useEffect, useState } from "react";
import { PageLink as Link, usePageNavigation } from "@/components/PageNavigation";
import { usePathname } from "next/navigation";
import { Activity, Flame, LogOut, Search, Settings2, Sparkles } from "lucide-react";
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
      <header className="sticky top-0 z-40 bg-canvas/95 backdrop-blur-xl">
        <div className="site-width">
          <div className="flex flex-wrap items-center gap-x-1 border-b border-line sm:gap-x-5 lg:h-[72px] lg:flex-nowrap xl:gap-x-10">
            <Link href="/" className="flex h-14 shrink-0 items-center gap-2.5" aria-label={adminMode ? "AI HOT 管理员首页" : "AI HOT"}>
              <span className="grid h-9 w-9 place-items-center rounded-[10px] bg-accent-soft text-accent-fg">
                <Flame size={23} strokeWidth={2.1} />
              </span>
              <span className="text-lg font-bold text-ink min-[360px]:text-xl">AI HOT</span>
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
            <div className="ml-auto flex shrink-0 items-center gap-0.5 sm:gap-2 max-[359px]:[&_.tool-button]:w-8">
              <button type="button" onClick={() => setCmdOpen(true)}
                className="tool-button xl:mr-1 xl:w-40 xl:justify-start xl:gap-2 xl:bg-subtle xl:px-3 xl:text-ink-3"
                aria-label="全局搜索" title="全局搜索">
                <Search size={17} />
                <span className="hidden text-[13px] xl:inline">搜索情报</span>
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
