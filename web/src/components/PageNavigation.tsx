"use client";

import { createContext, startTransition, useContext, useEffect, useOptimistic, useState, type ComponentProps, type ReactNode } from "react";
import NextLink from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { ArrowUp } from "lucide-react";
import { PUBLIC_SITE } from "@/lib/api";

const titles: Record<string, string> = {
  "": "今日情报", express: "X 圈动态", topics: "专题追踪", insights: "深度解读",
  repos: "开源热榜", discourse: "社区热议", graph: "关系图谱",
  digest: "日报周报", studio: "发帖工坊", sources: "信源监控", items: "原始情报",
  agent: "Agent 接入", rankings: "AI 排行榜", muse: "Muse 生态导航",
  settings: PUBLIC_SITE ? "个人 AI" : "平台设置", events: "事件详情", entities: "实体档案",
};

export function PageSkeleton({ path }: { path: string }) {
  const section = path.split("/")[1];
  const title = titles[section] || "AI HOT";
  const grid = section === "graph" || section === "topics";
  return (
    <section className="page-panel mobile-sheet px-4 py-4 sm:p-6" role="status" aria-label={`正在加载${title}`} aria-busy="true">
      <div className="flex items-center gap-3 border-b border-line pb-6">
        <h1 className="section-title">{title}</h1>
        <span className="h-4 w-4 rounded-full border-2 border-accent/25 border-t-accent motion-safe:animate-spin" />
      </div>
      <div aria-hidden="true" className={`mt-5 motion-safe:animate-pulse ${grid ? "grid gap-4 sm:grid-cols-2 xl:grid-cols-3" : "divide-y divide-line"}`}>
        {[0, 1, 2, 3, 4, 5].map((item) => (
          <div key={item} className={grid ? "space-y-5 rounded-lg border border-line p-5" : "space-y-3 py-5"}>
            <div className="h-3 w-24 rounded bg-subtle" />
            <div className="h-5 w-2/3 rounded bg-line/60" />
            <div className="h-3 w-5/6 rounded bg-subtle" />
          </div>
        ))}
      </div>
    </section>
  );
}

const Navigation = createContext<{ destination: string; show: (href: string) => void } | null>(null);

export function PageNavigation({ header, children }: { header: ReactNode; children: ReactNode }) {
  const pathname = usePathname();
  const [destination, show] = useOptimistic(pathname);
  const pending = destination !== pathname;
  const [showTop, setShowTop] = useState(false);

  useEffect(() => {
    const onScroll = () => setShowTop(window.scrollY > 680);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, [pathname]);

  return (
    <Navigation.Provider value={{ destination, show }}>
      {pending && (
        <div aria-hidden="true" className="fixed inset-x-0 top-0 z-50 h-0.5 overflow-hidden bg-accent/15">
          <div className="h-full w-1/2 animate-pulse rounded-r-full bg-accent" />
        </div>
      )}
      {header}
      <main id="main-content" tabIndex={-1} className={`site-width focus:outline-none ${pathname === "/studio" ? "py-6 sm:py-8 lg:py-9" : "py-3 sm:py-5 lg:py-6"}`}>
        {/* Keep the current page mounted so interrupted transitions preserve its state and scroll. */}
        <div inert={pending} className={pending ? "invisible" : undefined}>{children}</div>
        {pending && (
          <div className="fixed inset-x-0 bottom-0 top-[101px] z-30 overflow-hidden bg-canvas lg:top-[72px]">
            <div className="site-width py-3 sm:py-5 lg:py-6"><PageSkeleton path={destination} /></div>
          </div>
        )}
      </main>
      {showTop && (
        <button
          type="button"
          aria-label="返回顶部"
          title="返回顶部"
          onClick={() => window.scrollTo({ top: 0, behavior: "smooth" })}
          className="fixed bottom-5 right-5 z-30 inline-flex h-10 w-10 items-center justify-center rounded-full border border-line-strong bg-surface/95 text-ink-2 shadow-elevated backdrop-blur transition hover:border-accent hover:text-accent-fg"
        >
          <ArrowUp size={17} />
        </button>
      )}
    </Navigation.Provider>
  );
}

export function usePageNavigation() {
  const { destination, show } = useContext(Navigation)!;
  const router = useRouter();
  function push(href: string) {
    startTransition(() => {
      show(href.split(/[?#]/)[0]);
      router.push(href);
    });
  }
  return { destination, push };
}

export function PageLink({ href, ...props }: Omit<ComponentProps<typeof NextLink>, "href" | "onNavigate"> & { href: string }) {
  const { push } = usePageNavigation();
  return (
    <NextLink {...props} href={href} onNavigate={(event) => {
      event.preventDefault();
      push(href);
    }} />
  );
}
