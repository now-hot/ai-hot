import Link from "next/link";
import { ArrowLeft } from "lucide-react";
import { EventCardItem } from "@/components/EventCardItem";
import { serverFetchJson } from "@/lib/api";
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
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Link href="/" className="inline-flex items-center gap-1.5 text-xs font-medium text-ink-2 hover:text-accent-fg">
          <ArrowLeft className="h-3.5 w-3.5" />
          返回双屏情报台
        </Link>
        <div className="flex items-center gap-3 text-xs font-medium">
          <Link href="/graph" className="text-accent-fg hover:underline">
            在知识图谱中查看关系 →
          </Link>
          <Link href={`/discourse?q=${encodeURIComponent(decodedName)}`} className="text-ink-2 hover:text-accent-fg">
            查看相关观点讨论 →
          </Link>
        </div>
      </div>

      <section className="rounded-2xl border border-line bg-surface p-5 shadow-card sm:p-6">
        <div className="text-[11px] font-bold uppercase tracking-wider text-accent-fg">
          ENTITY INTELLIGENCE TIMELINE
        </div>
        <h1 className="font-editorial mt-1 text-2xl font-bold text-ink">{decodedName} 演进档案</h1>
        <p className="mt-1 text-xs text-ink-2">
          由多源事件自动沉淀的近 60 天公开动态时间线，每条记录均可回溯原始出处与关联社区讨论
        </p>

        <div className="mt-4 grid grid-cols-3 gap-3">
          <div className="rounded-xl border border-line bg-subtle/70 p-3.5">
            <div className="text-[11px] text-ink-3">收录事件</div>
            <div className="font-mono-num mt-1 text-2xl font-bold text-ink">
              {profile?.total_events ?? 0}
            </div>
          </div>
          <div className="rounded-xl border border-line bg-subtle/70 p-3.5">
            <div className="text-[11px] text-ink-3">官方 / 代码实锤</div>
            <div className="font-mono-num mt-1 text-2xl font-bold text-emerald-600 dark:text-emerald-300">
              {profile?.verified_events ?? 0}
            </div>
          </div>
          <div className="rounded-xl border border-line bg-subtle/70 p-3.5">
            <div className="text-[11px] text-ink-3">覆盖独立信源</div>
            <div className="font-mono-num mt-1 text-2xl font-bold text-accent-fg">
              {profile?.distinct_sources ?? 0}
            </div>
          </div>
        </div>
      </section>

      {profile?.events?.length ? (
        <div className="space-y-3">
          {profile.events.map((ev) => (
            <EventCardItem key={ev.id} event={ev} />
          ))}
        </div>
      ) : (
        <div className="rounded-2xl border border-dashed border-line-strong bg-surface p-10 text-center text-xs text-ink-3">
          近 60 天内暂无关于「{decodedName}」的事件记录。
        </div>
      )}
    </div>
  );
}
