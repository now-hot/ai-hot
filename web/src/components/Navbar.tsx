"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  Activity,
  FileText,
  GitBranch,
  LogOut,
  MessageSquareText,
  Network,
  PenTool,
  Radio,
  Search,
  Settings2,
} from "lucide-react";
import { ThemeToggle } from "@/components/ThemeToggle";
import { CommandPalette } from "@/components/CommandPalette";
import { PUBLIC_SITE } from "@/lib/api";

const adminMode = process.env.NEXT_PUBLIC_ADMIN_MODE === "true";

// 5 calm primary workspaces — secondary operational tools live neatly as utility icons on the right
const PRIMARY_NAV = [
  { href: "/", label: "今日情报", icon: Radio },
  { href: "/repos", label: "开源热榜", icon: GitBranch },
  { href: "/discourse", label: "社区热议", icon: MessageSquareText },
  { href: "/studio", label: "发帖工坊", icon: PenTool },
  { href: "/graph", label: "知识图谱", icon: Network },
];

const UTILITY_NAV = [
  { href: "/digest", label: "多周期简报", icon: FileText },
  { href: "/sources", label: "信源监控", icon: Activity },
  { href: "/settings", label: "AI 与知拾设置", icon: Settings2, privateOnly: true },
].filter((route) => !PUBLIC_SITE || !route.privateOnly);

export function Navbar() {
  const pathname = usePathname();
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
      <header className="sticky top-0 z-40 border-b border-line bg-surface/92 backdrop-blur-md">
        <div className={`mx-auto flex max-w-[1440px] items-center justify-between sm:px-6 ${adminMode ? "flex-wrap gap-1 px-2 py-2 lg:h-14 lg:flex-nowrap lg:gap-4 lg:px-6 lg:py-0" : "h-14 gap-4 px-4"}`}>
          {/* Calm Editorial Brand */}
          <Link href="/" className="flex shrink-0 items-center gap-2.5" aria-label={adminMode ? "AI HOT 管理员首页" : "AI HOT"}>
            <span className="font-editorial flex h-7 w-7 items-center justify-center rounded-lg bg-accent text-xs font-bold text-white shadow-sm">
              热
            </span>
            <span className={`font-editorial text-[16px] font-bold tracking-tight text-ink ${adminMode ? "hidden sm:inline" : ""}`}>
              AI HOT
            </span>
            {adminMode && <span className="text-xs font-semibold text-accent-fg">管理员</span>}
          </Link>

          {/* 5 Focused Primary Destinations */}
          <nav className={`flex items-center gap-1 overflow-x-auto ${adminMode ? "order-last w-full lg:order-none lg:w-auto" : ""}`}>
            {PRIMARY_NAV.map(({ href, label, icon: Icon }) => {
              const active = href === "/" ? pathname === "/" : pathname.startsWith(href);
              return (
                <Link
                  key={href}
                  href={href}
                  className={`relative flex items-center gap-1.5 whitespace-nowrap rounded-lg px-3 py-1.5 text-[13px] font-medium transition-colors ${
                    active
                      ? "bg-accent-soft text-accent-fg font-semibold"
                      : "text-ink-2 hover:bg-subtle hover:text-ink"
                  }`}
                >
                  <Icon className="h-3.5 w-3.5" strokeWidth={active ? 2.1 : 1.75} />
                  <span>{label}</span>
                </Link>
              );
            })}
          </nav>

          {/* Right Quiet Utility Bar */}
          <div className="flex shrink-0 items-center gap-1.5">
            <button
              type="button"
              onClick={() => setCmdOpen(true)}
              className="hidden items-center gap-2 rounded-lg border border-line bg-subtle/70 px-2.5 py-1.5 text-xs text-ink-3 transition hover:border-line-strong hover:text-ink lg:inline-flex"
              title="全局搜索与快速跳转 (Ctrl+K)"
            >
              <Search className="h-3.5 w-3.5" />
              <span>搜索...</span>
              <kbd className="kbd-key">⌘K</kbd>
            </button>

            <div className="hidden h-4 w-px bg-line sm:block mx-0.5" />

            {UTILITY_NAV.map(({ href, label, icon: Icon }) => {
              const active = pathname.startsWith(href);
              return (
                <Link
                  key={href}
                  href={href}
                  title={label}
                  className={`inline-flex h-8 w-8 items-center justify-center rounded-lg transition-colors ${
                    active
                      ? "bg-accent-soft text-accent-fg"
                      : "text-ink-3 hover:bg-subtle hover:text-ink"
                  }`}
                >
                  <Icon className="h-4 w-4" strokeWidth={1.8} />
                </Link>
              );
            })}

            <div className="ml-1">
              <ThemeToggle />
            </div>
            {adminMode && (
              <button type="button" onClick={logout} disabled={loggingOut} title="退出登录" aria-label="退出登录"
                className="inline-flex h-8 items-center gap-1 rounded-lg px-2 text-xs text-ink-2 hover:bg-subtle hover:text-ink disabled:opacity-50">
                <LogOut size={16} />
                <span className="hidden sm:inline">退出</span>
              </button>
            )}
          </div>
        </div>
      </header>

      <CommandPalette open={cmdOpen} onClose={() => setCmdOpen(false)} />
    </>
  );
}
