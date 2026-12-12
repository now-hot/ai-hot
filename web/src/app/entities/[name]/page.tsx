import { ArrowLeft, MessageSquareText, Network } from "lucide-react";
import { EntityTimeline } from "@/components/EntityTimeline";
import { PageLink as Link } from "@/components/PageNavigation";
import { serverFetchJson } from "@/lib/serverApi";
import type { EntityProfile } from "@/lib/types";

export const dynamic = "force-dynamic";

export default async function EntityProfilePage({
  params,
}: {
  params: Promise<{ name: string }>;
}) {
  const { name } = await params;
  const decodedName = decodeURIComponent(name);
  const profile = await serverFetchJson<EntityProfile>(
    `/api/events/entities/${encodeURIComponent(decodedName)}?days=60&limit=50`
  );

  return (
    <div className="mx-auto max-w-7xl">
      <nav aria-label="档案导航" className="mb-5 flex flex-wrap items-center gap-x-4 gap-y-3 text-[13px] font-medium text-ink-2">
        <Link href="/" className="mr-auto inline-flex items-center gap-1.5 hover:text-accent-fg">
          <ArrowLeft size={15} />今日情报
        </Link>
        <Link href="/graph" className="inline-flex items-center gap-1.5 hover:text-accent-fg">
          <Network size={15} />知识图谱
        </Link>
        <Link href={`/discourse?q=${encodeURIComponent(decodedName)}`} className="inline-flex items-center gap-1.5 text-accent-fg hover:underline">
          <MessageSquareText size={15} />相关讨论
        </Link>
      </nav>
      <header className="flex flex-wrap items-center justify-between gap-5 border-b border-line pb-5">
        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
          <h1 className="text-2xl font-bold text-ink">{decodedName}</h1>
          <span className="text-sm text-ink-3">实体档案{profile && ` · 近 ${profile.days} 天`}</span>
        </div>
        {profile && (
          <dl className="grid w-full grid-cols-3 divide-x divide-line text-center sm:w-auto">
            {[
              ["收录事件", profile.total_events],
              ["官方或代码核实", profile.verified_events],
              ["独立来源", profile.distinct_sources],
            ].map(([label, count]) => (
              <div key={label} className="flex flex-col-reverse gap-0.5 sm:px-4">
                <dt className="text-xs text-ink-3">{label}</dt>
                <dd className="text-xl font-semibold tabular-nums text-ink">{count}</dd>
              </div>
            ))}
          </dl>
        )}
      </header>
      {!profile ? (
        <div role="alert" className="py-16 text-center text-sm text-ink-2">
          档案暂时无法加载。<a className="text-accent-fg hover:underline" href={`/entities/${encodeURIComponent(decodedName)}`}>重试</a>
        </div>
      ) : profile.events.length ? (
        <EntityTimeline key={profile.entity} profile={profile} />
      ) : (
        <p className="py-16 text-center text-sm text-ink-3">近 {profile.days} 天内暂无关于「{decodedName}」的事件记录。</p>
      )}
    </div>
  );
}
