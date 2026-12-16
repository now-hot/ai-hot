"use client";

import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import {
  ArrowUpRight, ChartNoAxesColumn, Check, ChevronDown, CodeXml, Copy, Flame,
  Gauge, Info, PenLine, RefreshCw, Search, Table2, Wallet, X,
} from "lucide-react";
import { PageLink as Link } from "@/components/PageNavigation";
import { RankingChart } from "@/components/RankingChart";
import { apiFetch, formatRelativeTime } from "@/lib/api";
import { logos, modelBrand } from "@/lib/entityLogos";

type Model = {
  id: string; name: string; organization: string;
  intelligence: number | null; coding: number | null; speed: number | null; cost: number | null;
};
type Series = {
  name: string; score: number; news: number; community: number; previous: number | null;
  events: { id: string; title: string; time: string }[];
};
export type HeatData = {
  days: number; updated: string; scanned: number; comparable: boolean;
  coverage_start: string | null; items: Series[];
};
export type RankingData =
  | { state: "external" | "syncing" | "unavailable" }
  | { state: "ready"; version: number; updated: string; models: Model[] };
export type Row = {
  id: string; name: string; organization: string; score: number;
  rank?: number; model?: Model; series?: Series;
};

const aa = "https://artificialanalysis.ai";
const original = aa + "/leaderboards/models";
const boards = [
  { id: "intelligence", label: "综合能力", short: "综合", icon: ChartNoAxesColumn, metric: "智能指数",
    name: "Intelligence Index", link: aa + "/models#artificial-analysis-intelligence-index-chart",
    intro: "对比各模型在多项任务中的综合表现。", color: "text-accent-fg bg-accent-soft" },
  { id: "coding", label: "编程能力", short: "编程", icon: CodeXml, metric: "评测得分",
    name: "FrontierCode-AA 2.0", link: aa + "/evaluations/frontiercode-2-0#frontiercode-aa-20-score-chart",
    intro: "查看模型完成编程任务的平均得分。", color: "text-violet-700 bg-violet-50 dark:text-violet-300 dark:bg-violet-500/15" },
  { id: "speed", label: "输出速度", short: "速度", icon: Gauge, metric: "输出速度",
    name: "Output Speed", link: aa + "/models#speed-tabs",
    intro: "按每秒输出 token 数比较，包含首字等待时间。", color: "text-teal-700 bg-teal-50 dark:text-teal-300 dark:bg-teal-500/15" },
  { id: "value", label: "能力与成本", short: "成本", icon: Wallet, metric: "每任务成本",
    name: "Intelligence Index vs. Cost per Task", link: aa + "/models#intelligence-per-task-tabs",
    intro: "在散点图中对比智能指数和每项任务的美元成本。", color: "text-amber-700 bg-amber-50 dark:text-amber-300 dark:bg-amber-500/15" },
] as const;
const localBoard = { id: "heat", label: "本站热度", short: "热度", metric: "关联事件", icon: Flame } as const;
export type Board = typeof boards[number]["id"] | "heat";

function stamp(date?: string | null, full = false) {
  if (!date) return "";
  return new Intl.DateTimeFormat("zh-CN", {
    year: full ? "numeric" : undefined, month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit",
    timeZone: "Asia/Shanghai", hourCycle: "h23",
  }).format(new Date(date));
}

function metric(row: Row, tab: Board) {
  if (tab === "speed") return `${row.score} tokens/s`;
  if (tab === "value") return "$" + row.score;
  if (tab === "heat") return `${row.score} 起`;
  if (tab === "coding") return row.score.toFixed(1) + "%";
  return String(row.score);
}

function Brand({ row, large = false }: { row: Row; large?: boolean }) {
  const src = logos[modelBrand(row.name, row.organization)]?.src;
  const size = large ? 32 : 24;
  return (
    <span aria-hidden="true" className={`inline-flex shrink-0 items-center justify-center rounded-xl border border-line font-bold ${src ? "bg-white" : "bg-subtle text-ink-2"} ${large ? "h-12 w-12" : "h-9 w-9"}`}>
      {src ? <img src={src} width={size} height={size} alt="" /> : row.name[0]?.toUpperCase()}
    </span>
  );
}

function SourceLinks({ state, requested }: { state?: RankingData["state"]; requested: string | null }) {
  return (
    <section className="page-panel mobile-sheet overflow-hidden" aria-label="Artificial Analysis 官方图表">
      <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-4 sm:px-6 sm:py-5">
        <div>
          <h2 className="text-base font-bold text-ink sm:text-lg">Artificial Analysis <span className="ml-1 text-sm font-medium text-ink-2">官方图表</span></h2>
          <p className="mt-1 text-xs leading-5 text-ink-3 sm:text-[13px]">
            {state === "syncing" ? "正在同步官方数据，可先查看原图。" :
              !state || state === "unavailable" ? "官方数据暂时未能同步，请查看原图。" :
              "点击图表名称，在官网查看最新分数、模型版本和推理配置。"}
          </p>
        </div>
        <a href={original} target="_blank" rel="noreferrer" className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-accent px-3 text-[13px] font-semibold text-white shadow-action hover:brightness-95">
          打开官方总榜 <ArrowUpRight size={16} />
        </a>
      </div>
      <div className="grid grid-cols-2 border-t border-line lg:grid-cols-4">
        {boards.map(({ id, label, name, color, intro, link, icon: Icon }) => (
          <a key={id} href={link} target="_blank" rel="noreferrer" aria-label={label + "官方原图"}
            className={`group relative flex min-w-0 flex-col gap-2 border-line px-4 py-4 transition-colors odd:border-r hover:bg-subtle focus-visible:-outline-offset-2 max-lg:[&:nth-child(n+3)]:border-t sm:px-6 lg:py-5 lg:[&:not(:last-child)]:border-r ${requested === id ? "bg-accent-soft" : ""}`}>
            <div className="flex items-center justify-between">
              <span className={`inline-flex h-9 w-9 items-center justify-center rounded-xl ${color}`}><Icon size={19} /></span>
              <ArrowUpRight className="text-ink-3 transition-transform group-hover:-translate-y-0.5 group-hover:translate-x-0.5 group-hover:text-accent-fg" size={17} />
            </div>
            <div>
              <h3 className="font-semibold text-ink group-hover:text-accent-fg">{label}</h3>
              <p className="mt-0.5 text-xs leading-5 text-ink-2">{name}</p>
            </div>
            <p className="hidden text-[13px] leading-5 text-ink-3 sm:block">{intro}</p>
          </a>
        ))}
      </div>
      <div className="flex flex-wrap items-center gap-x-5 gap-y-2 border-t border-line bg-subtle/40 px-4 py-3 text-xs text-ink-2 sm:px-6">
        <span className="text-ink-3">更多原图</span>
        {[
          ["编程智能体", "/agents/coding-agents#coding-agents-performance-chart-tabs"],
          ["任务耗时", "/models#agentic-speed-tabs"], ["任务成本", "/models#cost-tabs"],
        ].map(([label, path]) => (
          <a key={path} className="inline-flex items-center gap-1 hover:text-accent-fg" href={aa + path} target="_blank" rel="noreferrer">
            {label} <ArrowUpRight size={13} />
          </a>
        ))}
      </div>
    </section>
  );
}

export function RankingsClient({ initialData, initialHeat }: { initialData: RankingData | null; initialHeat: HeatData | null }) {
  const params = useSearchParams();
  const requested = params.get("tab");
  const [data, setData] = useState(initialData);
  const [heat, setHeat] = useState(initialHeat);
  const [days, setDays] = useState(7);
  const [query, setQuery] = useState("");
  const [view, setView] = useState<"chart" | "table">("chart");
  const [selected, setSelected] = useState("");
  const [limit, setLimit] = useState(20);
  const [showInfo, setShowInfo] = useState(false);
  const [copied, setCopied] = useState("");
  const [refresh, setRefresh] = useState(0);
  const [error, setError] = useState(false);
  const api = data?.state === "ready" ? data : null;
  const tabs = [...boards, localBoard];
  const active = !api ? localBoard : tabs.find(item => item.id === requested) ?? boards[0];
  const tab = active.id;
  const isHeat = tab === "heat";
  const source = active.id === "heat" ? null : active;
  const heatData = heat?.days === days ? heat : null;
  const period = days === 1 ? "24 小时" : `${days} 天`;
  const partial = heatData?.coverage_start && Date.parse(heatData.coverage_start) > Date.parse(heatData.updated) - days * 86_400_000;
  const syncTime = isHeat ? heatData?.updated : api?.updated;
  const version = api && (tab === "intelligence" || tab === "value") ? " · 指数 v" + api.version : "";
  const headline = source ? source.name + version :
    `AI HOT · 近 ${period} 关联事件${partial ? " · 记录始于 " + stamp(heatData?.coverage_start) : ""}`;
  const syncLabel = `同步于 ${stamp(syncTime, true)}（北京时间）`;
  const basis = source
    ? source.intro + (tab === "value" ? "表格按每项任务成本升序排列。" : "按官方原始数值从高到低展示。") +
      "保留接口中的模型版本和推理配置，缺测项不参与比较。官网可另选模型范围，显示顺序以原图为准。"
    : `按最近活跃时间统计近 ${period} 的 ${heatData?.scanned ?? 0} 起本站事件。同一系列在同一事件内只计一次，包含常见别名和同名产品。${heatData?.comparable ? "变化量对比此前等长时段。" : "上期记录不足，暂不显示增减。"}`;

  useEffect(() => {
    if (!copied) return;
    const timer = window.setTimeout(() => setCopied(""), 2400);
    return () => window.clearTimeout(timer);
  }, [copied]);

  useEffect(() => {
    if (initialData && initialData.state !== "syncing") return;
    const controller = new AbortController();
    let timer: number | undefined;
    async function read(attempt: number) {
      try {
        const res = await apiFetch("/api/rankings", { cache: "no-store", signal: controller.signal });
        if (!res.ok) throw new Error();
        const next: RankingData = await res.json();
        if (controller.signal.aborted) return;
        if (next.state === "syncing" && attempt < 8) {
          timer = window.setTimeout(() => void read(attempt + 1), 4000);
        } else {
          setData(next.state === "syncing" ? { state: "unavailable" } : next);
        }
      } catch {
        if (!controller.signal.aborted) setData({ state: "unavailable" });
      }
    }
    timer = window.setTimeout(() => void read(0), 1600);
    return () => { controller.abort(); window.clearTimeout(timer); };
  }, [initialData]);

  useEffect(() => {
    if (!isHeat || heat?.days === days) return;
    const controller = new AbortController();
    setError(false);
    async function read() {
      try {
        const response = await apiFetch(`/api/rankings/heat?days=${days}`, { cache: "no-store", signal: controller.signal });
        if (!response.ok) throw new Error();
        const next: HeatData = await response.json();
        if (!controller.signal.aborted) setHeat(next);
      } catch {
        if (!controller.signal.aborted) setError(true);
      }
    }
    void read();
    return () => controller.abort();
  }, [days, isHeat, heat?.days, refresh]);

  const rows = useMemo(() => {
    if (tab === "heat") {
      let rank = 0;
      return (heatData?.items ?? []).map((series, index, list): Row => {
        if (!index || list[index - 1].score !== series.score) rank = index + 1;
        return {
          id: series.name, name: series.name, organization: `${series.news} 新闻 · ${series.community} 讨论`,
          score: series.score, rank, series,
        };
      });
    }
    const result: Row[] = [];
    for (const model of api?.models ?? []) {
      const raw = tab === "value" ? model.cost : model[tab];
      if (raw == null || (tab === "value" && model.intelligence == null)) continue;
      result.push({
        id: model.id, name: model.name, organization: model.organization,
        score: tab === "coding" ? raw * 100 : raw, model,
      });
    }
    return result.sort((a, b) => tab === "value" ? a.score - b.score : b.score - a.score);
  }, [api, heatData, tab]);

  const visible = useMemo(() => {
    const terms = query.toLowerCase().replace(/[\s._-]/g, "").split(/[,，、]/).filter(Boolean);
    if (!terms.length) return rows;
    return rows.filter(row => {
      const text = `${row.name} ${row.organization}`.toLowerCase().replace(/[\s._-]/g, "");
      return terms.some(term => text.includes(term));
    });
  }, [query, rows]);
  const current = visible.find(row => row.id === selected) ?? visible[0];

  function resetSelection() {
    setLimit(20);
    setSelected("");
    setCopied("");
  }
  function changeTab(id: Board) {
    if (tab === id) return;
    const url = new URL(window.location.href);
    if (id === "intelligence") url.searchParams.delete("tab");
    else url.searchParams.set("tab", id);
    window.history.replaceState(null, "", url);
    resetSelection();
    setQuery("");
  }

  async function copyList() {
    const items = visible.slice(0, 10).map(row =>
      `${row.rank ? row.rank + ". " : ""}${row.name}  ${metric(row, tab)}${tab === "value" ? " · 智能指数 " + row.model!.intelligence : ""}`
    );
    try {
      await navigator.clipboard.writeText([
        `AI HOT · ${active.label}${query.trim() ? "（筛选结果）" : ""}`, headline,
        ...items, "", basis, source ? "来源 · Artificial Analysis " + source.link : "来源 · AI HOT 本站事件", syncLabel,
      ].join("\n"));
      setCopied(`已复制 ${items.length} 条`);
    } catch { setCopied("复制失败，请检查剪贴板权限"); }
  }

  const chartName = active.label + (query.trim() ? "（筛选结果）" : "");
  const chartSource = source ? "数据来源 · Artificial Analysis (artificialanalysis.ai)" : "AI HOT · 蓝色为新闻，绿色为社区讨论";
  return (
    <div className="min-w-0 space-y-4 max-sm:-my-3 sm:space-y-5">
      <header className="flex flex-wrap items-center justify-between gap-2 max-sm:-mx-4 max-sm:bg-surface max-sm:px-4 max-sm:py-3 max-sm:!mb-[-16px]">
        <h1 className="section-title">AI 排行榜</h1>
        {api && <a className="inline-flex items-center gap-1 text-sm font-medium text-accent-fg hover:underline"
          href={original} target="_blank" rel="noreferrer">Artificial Analysis 总榜 <ArrowUpRight size={15} /></a>}
      </header>
      {!api && <SourceLinks state={data?.state} requested={requested} />}
      <div className="grid min-w-0 items-start gap-4 lg:grid-cols-[minmax(0,1fr)_302px] xl:grid-cols-[minmax(0,1fr)_344px] xl:gap-5">
        <section className="page-panel mobile-sheet overflow-hidden" aria-label={source ? "AI 模型评测" : "AI HOT 事件热度"}>
          {api ? (
            <div role="tablist" aria-label="AI 榜单类型" className="flex justify-between gap-1 border-b border-line px-4 sm:justify-start sm:gap-6 sm:px-5 xl:gap-9 xl:px-6">
              {tabs.map(({ id, label, short, icon: Icon }, i) => (
                <button type="button" key={id} id={`board-${id}`} role="tab" aria-controls="rank-table"
                  aria-selected={tab === id} tabIndex={tab === id ? 0 : -1} onClick={() => changeTab(id)}
                  aria-label={label} onKeyDown={event => {
                    const n = tabs.length;
                    const next = event.key === "ArrowRight" ? (i + 1) % n : event.key === "ArrowLeft" ? (i + n - 1) % n
                      : event.key === "Home" ? 0 : event.key === "End" ? n - 1 : -1;
                    if (next < 0) return;
                    event.preventDefault();
                    const target = tabs[next].id;
                    document.getElementById(`board-${target}`)?.focus();
                    changeTab(target);
                  }}
                  className="-mb-px inline-flex h-11 shrink-0 items-center justify-center gap-1.5 border-b-2 border-transparent text-sm font-medium text-ink-2 hover:text-accent-fg aria-selected:border-accent aria-selected:font-bold aria-selected:text-accent-fg sm:h-14">
                  <Icon size={16} className="hidden sm:block" /><span className="sm:hidden">{short}</span><span className="hidden sm:inline">{label}</span>
                </button>
              ))}
            </div>
          ) : (
            <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 border-b border-line px-4 py-3.5 sm:px-6">
              <h2 className="flex items-center gap-1.5 text-base font-bold text-ink">
                <Flame className="text-orange-500" size={18} />AI HOT 本站热度
              </h2>
              <span className="text-xs text-ink-3">按本站新闻和讨论中的提及次数统计</span>
            </div>
          )}
          <div id="rank-table" role={api ? "tabpanel" : undefined} aria-labelledby={api ? `board-${tab}` : undefined}>
            <div className="space-y-2 px-4 py-3 sm:px-5 sm:py-4 xl:px-6">
              <div className="flex flex-wrap items-center gap-2 sm:gap-3">
                <div className="relative min-w-[130px] flex-1 sm:max-w-80">
                  <Search size={15} className="pointer-events-none absolute left-3 top-2.5 text-ink-3" />
                  <input type="text" value={query} maxLength={100} aria-label="搜索榜单" placeholder={isHeat ? "搜索模型系列" : "搜索模型或机构"}
                    title="多个名称用逗号分隔" className="h-9 w-full rounded-lg border border-line bg-subtle pl-9 pr-7 text-[13px] text-ink placeholder:text-ink-3 focus:bg-surface"
                    onChange={e => { setQuery(e.target.value); resetSelection(); }} />
                  {query && <button type="button" aria-label="清空搜索" className="tool-button absolute right-0 top-0" onClick={() => { setQuery(""); resetSelection(); }}><X size={14} /></button>}
                </div>
                {isHeat && (
                  <div className="section-tabs max-sm:order-2" role="group" aria-label="统计时段">
                    {[1, 7, 30].map(n => (
                      <button type="button" key={n} aria-pressed={days === n} onClick={() => { setDays(n); resetSelection(); }} className="max-sm:px-2">
                        {n === 1 ? "24 小时" : `${n} 天`}
                      </button>
                    ))}
                  </div>
                )}
                <div className="section-tabs ml-auto max-sm:[&>button]:px-2 max-[359px]:[&_svg]:hidden" role="group" aria-label="展示方式">
                  <button type="button" aria-pressed={view === "chart"} onClick={() => { setView("chart"); if (view !== "chart") resetSelection(); }}>
                    <ChartNoAxesColumn size={15} />图表
                  </button>
                  <button type="button" aria-pressed={view === "table"} onClick={() => { setView("table"); if (view !== "table") resetSelection(); }}>
                    <Table2 size={15} />表格
                  </button>
                </div>
                <button className="inline-flex h-9 items-center justify-center gap-1.5 rounded-lg px-1 text-[13px] font-medium text-ink-2 hover:text-accent-fg disabled:opacity-50 max-sm:order-3 max-sm:ml-auto"
                  disabled={!visible.length} type="button" onClick={copyList} title="复制筛选后的前 10 条与来源">
                  {copied.startsWith("已") ? <Check size={15} /> : <Copy size={15} />}
                  {copied.startsWith("已") ? copied : "复制文字"}
                </button>
              </div>
              {copied && <p role="status" className={copied.startsWith("已") ? "sr-only" : "text-sm text-ink-2"}>{copied}</p>}
              <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1 text-xs leading-5 text-ink-3">
                {source ? (
                  <a href={source.link} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-accent-fg hover:underline">
                    Artificial Analysis · {headline} <ArrowUpRight size={13} />
                  </a>
                ) : <span>{headline}</span>}
                {syncTime && <span>{stamp(syncTime)} 更新 · 北京时间</span>}
                <button type="button" aria-expanded={showInfo} className="inline-flex items-center gap-1 text-ink-2 lg:hidden" onClick={() => setShowInfo(!showInfo)}>
                  <Info size={14} />统计说明
                </button>
              </div>
              {showInfo && <p className="rounded-lg bg-subtle p-3 text-[13px] leading-6 text-ink-2 lg:hidden">{basis}</p>}
            </div>
            {isHeat && !heatData ? (
              <div role="status" className="py-12 text-center text-sm text-ink-3">
                {error ? <button type="button" onClick={() => setRefresh(v => v + 1)} className="inline-flex items-center gap-2 text-accent-fg">
                  <RefreshCw size={15} />热度数据暂不可用，重新加载
                </button> : "正在统计本站热度…"}
              </div>
            ) : !visible.length ? (
              <div role="status" className="space-y-3 border-t border-line px-4 py-12 text-center text-sm text-ink-2">
                {query.trim() ? <>没有匹配的模型
                  <button type="button" className="ml-3 text-accent-fg" onClick={() => { setQuery(""); resetSelection(); }}>清除筛选</button>
                </> : source ? <>
                  <p>本次同步未包含这项评测，请查看官方原图。</p>
                  <a href={source.link} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-accent-fg hover:underline">打开{source.label}原图 <ArrowUpRight size={15} /></a>
                </> : "本时段暂无关联事件"}
              </div>
            ) : view === "chart" ? (
              <>
                <RankingChart key={[tab, query, days, visible.length].join("|")} tab={tab} rows={visible} selected={current}
                  onSelect={setSelected} title={chartName} subtitle={headline} source={`${chartSource}   ·   ${syncLabel}`} />
                <div className="border-t border-line p-4 sm:p-5 lg:hidden">
                  <RowDetails row={current} tab={tab} />
                </div>
              </>
            ) : (
              <div className="border-t border-line">
                <div className="flex items-center justify-between gap-3 bg-subtle px-4 py-2.5 text-xs font-medium text-ink-3 sm:px-6">
                  <span>{isHeat ? "模型系列" : "模型 / 机构"} · {visible.length} 项</span>
                  <span>{tab === "value" ? "智能指数 / 每任务成本" : active.metric}</span>
                </div>
                <ul className="divide-y divide-line">
                  {visible.slice(0, limit).map(row => {
                    const expanded = row.id === selected;
                    return (
                      <li key={row.id}>
                        <button type="button" className={`flex w-full items-center gap-2 px-4 py-3 text-left hover:bg-surface-hover sm:gap-3 sm:px-6 ${row === current ? "lg:bg-accent-soft" : ""} ${expanded ? "max-lg:bg-accent-soft" : ""}`}
                          aria-expanded={expanded} onClick={() => setSelected(expanded && window.innerWidth < 1024 ? "" : row.id)}>
                          {row.rank && <span className="w-6 text-center text-sm tabular-nums text-ink-3">{row.rank}</span>}
                          <Brand row={row} />
                          <span className="min-w-0 flex-1">
                            <span className="block text-sm font-semibold leading-5 text-ink [overflow-wrap:anywhere]">{row.name}</span>
                            <span className="mt-1 block truncate text-xs text-ink-3">{row.organization}</span>
                          </span>
                          <span className="text-right text-[13px] font-semibold tabular-nums text-ink sm:text-sm">
                            {tab === "value" && <span className="mr-2 font-normal text-ink-3">{row.model!.intelligence}</span>}
                            {metric(row, tab)}
                          </span>
                          <ChevronDown size={14} className={`text-ink-3 lg:hidden ${expanded ? "rotate-180" : ""}`} />
                        </button>
                        {expanded && <div className="p-4 lg:hidden"><RowDetails row={row} tab={tab} inline /></div>}
                      </li>
                    );
                  })}
                </ul>
                {limit < visible.length && <button className="flex w-full items-center justify-center gap-1.5 border-t border-line py-4 text-sm font-medium text-accent-fg" type="button"
                  onClick={() => setLimit(n => n + 20)}>显示更多 · 还有 {visible.length - limit} 项<ChevronDown size={16} /></button>}
              </div>
            )}
          </div>
        </section>
        <aside aria-label="排名详情" className="page-panel sticky top-24 hidden max-h-[calc(100dvh-120px)] overflow-y-auto overscroll-contain p-5 lg:block xl:p-6">
          {current && <RowDetails row={current} tab={tab} />}
          <section className={current ? "mt-5 border-t border-line pt-4" : ""}>
            <h2 className="mb-2 flex items-center gap-1.5 text-sm font-semibold text-ink"><Info size={15} className="text-ink-3" />统计说明</h2>
            <p className="mb-2.5 text-[13px] leading-6 text-ink-2">{basis}</p>
            {source && <a href={source.link} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-xs text-accent-fg hover:underline">
              查看 Artificial Analysis 原图 <ArrowUpRight size={13} />
            </a>}
          </section>
        </aside>
      </div>
    </div>
  );
}

function RowDetails({ row, tab, inline }: { row: Row; tab: Board; inline?: boolean }) {
  const { model, series } = row;
  const change = series?.previous == null ? null : series.score - series.previous;
  return (
    <div className="min-w-0 space-y-4">
      {!inline && <div className="flex items-center gap-3">
        <Brand row={row} large />
        <div className="min-w-0">
          <h2 className="text-lg font-bold leading-snug text-ink">{row.name}</h2>
          <p className="mt-1 text-xs text-ink-3">{row.organization}</p>
        </div>
      </div>}
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-accent-soft px-4 py-3 text-[13px] font-medium text-ink-2">
        <span>{series ? `本站热度 #${row.rank}` : boards.find(b => b.id === tab)?.metric}</span>
        <span className="brand-type text-xl tabular-nums text-accent-fg">{metric(row, tab)}</span>
      </div>
      {model && (
        <dl className="space-y-2.5 text-[13px] text-ink-2 [&>div]:flex [&>div]:justify-between [&>div]:gap-3 [&_dd]:text-right [&_dd]:font-medium [&_dd]:tabular-nums [&_dd]:text-ink">
          {model.intelligence != null && tab !== "intelligence" && <div><dt>智能指数</dt><dd>{model.intelligence}</dd></div>}
          {model.coding != null && tab !== "coding" && <div><dt>FrontierCode-AA 2.0</dt><dd>{(model.coding * 100).toFixed(1)}%</dd></div>}
          {model.speed != null && tab !== "speed" && <div><dt>输出速度</dt><dd>{model.speed} tokens/s</dd></div>}
          {model.cost != null && tab !== "value" && <div><dt>每任务成本</dt><dd>${model.cost}</dd></div>}
        </dl>
      )}
      {change != null && <p className="text-[13px] text-ink-2">较上期 {change > 0 ? "+" : ""}{change} 起</p>}
      {series && (
        <section className="border-t border-line pt-4">
          <h3 className="mb-1 text-sm font-semibold text-ink">近期情报</h3>
          <div className="divide-y divide-line">
            {series.events.map(event => (
              <div key={event.id} className="py-2.5">
                <Link className="line-clamp-2 text-[13px] leading-5 text-ink hover:text-accent-fg [overflow-wrap:anywhere]" href={`/events/${event.id}`}>{event.title}</Link>
                <div className="mt-1.5 flex items-center justify-between gap-2 text-xs text-ink-3">
                  <time dateTime={event.time} suppressHydrationWarning>{formatRelativeTime(event.time)}</time>
                  <Link className="inline-flex items-center gap-1 text-accent-fg hover:underline" href={`/studio?event=${event.id}`}><PenLine size={13} />用这条写帖</Link>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}
