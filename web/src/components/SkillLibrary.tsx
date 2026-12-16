"use client";

import { useEffect, useRef, useState } from "react";
import {
  ArrowLeft, ArrowUpRight, Check, Clock3, Columns2, Copy, Download, Library,
  Pencil, Plus, Search, Sparkles, Star, Upload, UserRound, X,
} from "lucide-react";
import type { ContentSkill, EventCard } from "@/lib/types";

export type SkillPreferences = { favorites: string[]; recent: string[]; defaults: Record<string, string> };
type PickReason = { id: string; reason: string };

// The ranking uses information already in the workbench. Never fetch or send material just to browse.
export function recommendSkills(skills: ContentSkill[], events: EventCard[], topic: string, facts: string[],
  quotes: number, reflection: string, prefs: SkillPreferences): PickReason[] {
  const pool = skills.filter(s => s.enabled);
  const result: PickReason[] = [];
  function pick(slug: string, reason: string) {
    if (result.length === 3) return;
    const match = pool.find(s => s.slug === slug || s.id === slug);
    if (match && !result.some(p => p.id === match.id)) result.push({ id: match.id, reason });
  }
  const text = [topic, ...facts, ...events.map(e => [e.title_zh || e.title, e.summary_zh || e.summary, e.primary_url].join(" "))].join(" ");
  const many = events.length > 1;
  const hasRepo = events.some(e => e.deep_brief_json?.repo_intel?.repo || e.category === "opensource") || /github\.com\/|开源|仓库/i.test(text);
  const research = events.some(e => e.category === "research") || /论文|arxiv|数据集|学术研究/i.test(text);
  if (/横评|对比|区别|比较|\bvs\.?\b/i.test(text)) pick("wechat-compare", "按同一标准比较差异与适用条件");
  if (quotes) pick("x-thread-debate", "已选 " + quotes + " 条评论，可分帖呈现不同声音");
  if (research) pick("newsletter-research", "适合按研究方法、证据和局限展开");
  if (hasRepo) pick("github-repo-review", "包含开源项目，可整理接入条件和项目指标");
  if (many) {
    pick("x-thread-news", events.length + " 条情报，适合逐条梳理");
    pick("wechat-weekly", "多条素材可按主题合并成一期专栏");
    pick("daily-morning-brief", "把多条动态压缩成群分享摘要");
  }
  if (/步骤|教程|指南|如何|安装|上手/.test(text)) {
    pick("x-thread-steps", "把操作和验证结果拆成连续短帖");
    pick("xhs-checklist", "把使用条件整理为可收藏的清单");
  }
  if (/传闻|争议|辟谣|核实|真假/.test(text) || events.some(e => e.credibility_status === "unverified"))
    pick("toutiao-evidence", "区分已证实的事实和待核实的说法");
  if (/时间线|进展|历程/.test(text) || events.some(e => e.item_count >= 4))
    pick("toutiao-timeline", "按报道时间梳理进展");
  if (reflection.trim()) pick("x-take", "用已填写的个人观点带出证据");
  if (/\d+(?:\.\d+)?\s*(?:[%％倍万亿秒天元]|[kmg]b|分钟|美元)/i.test(text) || events.some(e => e.deep_brief_json?.hard_signals?.length))
    pick("x-data", "材料包含数字，可以围绕一个指标写短帖");
  if (/发布|更新|上线|开放|版本|推出/.test(text) || events.some(e => ["product", "model_release"].includes(e.category))) {
    pick("wechat-release", "从更新信息提炼新功能与使用条件");
    pick("toutiao-impact", "解释变化会影响哪些读者");
  }
  if (hasRepo) {
    pick("x-launch", "用一条短帖介绍开源项目");
    pick("newsletter-engineer", "整理版本和迁移注意事项");
  }
  if (research) pick("wechat-explainer", "把研究概念讲给非专业读者");
  if (quotes || events.some(e => e.deep_brief_json?.opinion_synthesis?.length))
    pick("x-thread-debate", "素材包含可引用的社区声音");
  for (const id of prefs.favorites) pick(id, "来自你的收藏");
  for (const id of prefs.recent) pick(id, "最近使用过的写法");
  pick("wechat-deep-article", "从事实、影响和局限展开长文");
  pick("toutiao-article", "适合面向大众梳理一条新闻");
  pick("x-single-post", "用一条短帖说清核心变化");
  for (const entry of pool) pick(entry.id, entry.description || "可用写作技能");
  return result;
}

type LibraryProps = {
  skills: ContentSkill[];
  current?: ContentSkill;
  platforms: Record<string, { label: string }>;
  prefs: SkillPreferences;
  onPrefs: (value: SkillPreferences) => void;
  onSelect: (id: string) => void;
  onClose: () => void;
  onExport: (entry: ContentSkill) => void;
  onManage: (action: "edit" | "copy" | "new" | "import", entry?: ContentSkill) => void;
  recommendations: PickReason[];
};

const filters = [
  ["all", "全部", Library], ["suggested", "推荐", Sparkles], ["mine", "我的", UserRound],
  ["favorites", "收藏", Star], ["recent", "最近", Clock3],
] as const;
const tool = "inline-flex min-h-9 items-center justify-center gap-1.5 rounded-lg px-2 text-[13px] font-medium text-ink-2 hover:bg-subtle";
const primary = "inline-flex h-10 items-center justify-center gap-1.5 rounded-lg bg-accent px-3 text-sm font-semibold text-white hover:brightness-95 disabled:opacity-50";
const platformColors: Record<string, string> = {
  wechat: "bg-emerald-500", toutiao: "bg-red-500", x_post: "bg-ink", x_thread: "bg-slate-500",
  xiaohongshu: "bg-rose-400", short_video: "bg-amber-500", newsletter: "bg-sky-500", custom: "bg-violet-400",
};

function Sample({ entry }: { entry: ContentSkill }) {
  const text = entry.example_output.trim();
  const x = entry.platform.startsWith("x_");
  const posts = entry.platform === "x_thread" ? text.split(/^\s*---\s*$/m) : [text];
  const wechat = entry.platform === "wechat";
  return (
    <div className="space-y-2" aria-label="成稿示例">
      <p className="text-xs leading-5 text-ink-3">{entry.is_builtin ? "虚构素材「纸舟」· 写法节选" : "个人风格示例"} · 不调用 AI</p>
      {x ? (
        <div className="rounded-xl border border-line bg-surface px-4">
          {posts.map((post, i) => <div key={i} className="relative flex gap-2.5 py-3">
            {i + 1 < posts.length && <span className="absolute -bottom-3 left-4 top-12 w-px bg-line-strong" />}
            <span className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-ink text-xs font-bold text-surface">{i + 1}</span>
            <div>
              <div className="mb-1 text-xs font-semibold text-ink">{posts.length > 1 ? "串帖 " + (i + 1) + " / " + posts.length : "X 单帖"}</div>
              <p className="whitespace-pre-wrap text-sm leading-6 text-ink">{post.trim()}</p>
            </div>
          </div>)}
        </div>
      ) : (
        <article className="space-y-3 rounded-xl border border-line bg-surface p-4 text-sm leading-7 text-ink">
          {text.split(/\n+/).map((line, i) => {
            if (line.startsWith("# ")) return <h4 key={i} className="text-lg font-bold leading-7">{line.slice(2)}</h4>;
            if (line.startsWith("## ")) return <h5 key={i} className={"font-semibold " + (wechat ? "border-l-[3px] border-emerald-500 pl-2" : "")}>{line.slice(3)}</h5>;
            return <p key={i} className={entry.platform === "toutiao" ? "text-[15px]" : ""}>{line}</p>;
          })}
        </article>
      )}
    </div>
  );
}

export function SkillLibrary({ skills, current, platforms, prefs, onPrefs, onSelect, onClose, onManage, onExport, recommendations }: LibraryProps) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [query, setQuery] = useState("");
  const [scope, setScope] = useState("all");
  const [platform, setPlatform] = useState("");
  const [active, setActive] = useState(current?.id);
  const [detail, setDetail] = useState(false);
  const [compare, setCompare] = useState<string[] | null>(null);
  const [rules, setRules] = useState(false);
  const list = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = dialog.current!;
    el.showModal();
    if (window.matchMedia("(pointer: fine)").matches) el.querySelector("input")?.focus();
    return () => el.close();
  }, []);
  useEffect(() => { list.current?.scrollTo(0, 0); }, [scope, platform, query]);
  const samples = skills.filter(s => s.enabled && s.example_output.trim());
  const reasons = new Map(recommendations.map(p => [p.id, p.reason]));
  const ids = scope === "favorites" ? prefs.favorites : scope === "recent" ? prefs.recent : recommendations.map(p => p.id);
  const inScope = (s: ContentSkill) => scope === "all" || (scope === "mine" ? !s.is_builtin : ids.includes(s.id));
  const visible = skills.filter(s => (!platform || s.platform === platform) && inScope(s) &&
    [s.name, s.description, s.slug, s.tone, s.target_audience, s.output_structure, platforms[s.platform]?.label,
      s.platform, s.platform.startsWith("x_") ? "推特 Twitter" : ""].join(" ").toLowerCase().includes(query.trim().toLowerCase()));
  if (scope === "recent" || scope === "suggested") visible.sort((a, b) => ids.indexOf(a.id) - ids.indexOf(b.id));
  else if (current && scope === "all" && !query && !platform) {
    const rank = (s: ContentSkill) => s.id === current.id ? 0 : s.platform === current.platform ? 1 : 2;
    visible.sort((a, b) => rank(a) - rank(b));
  }
  const entry = visible.find(s => s.id === active) || visible[0];
  const isDefault = entry && prefs.defaults[entry.platform] === entry.id;
  const refUrl = entry?.rules_json?.reference_url;
  const mobileBack = detail && entry;
  function moveSelection(direction: number) {
    if (!entry) return;
    const index = (visible.indexOf(entry) + direction + visible.length) % visible.length;
    setActive(visible[index].id);
    list.current?.children[index]?.scrollIntoView({ block: "nearest" });
  }
  const toggleFavorite = (id: string) => onPrefs({ ...prefs, favorites: prefs.favorites.includes(id)
    ? prefs.favorites.filter(key => key !== id) : [id, ...prefs.favorites] });
  function chooseFilter(key: string, channel = "") {
    setScope(key);
    setPlatform(channel);
    setDetail(false);
    setActive(key === "suggested" || key === "recent" ? undefined : current?.id);
    setRules(false);
  }
  function compareExamples() {
    const first = samples.find(s => s.id === entry?.id) || samples[0];
    const next = samples.find(s => s.id !== first.id && s.platform === first.platform)
      || samples.find(s => s.id !== first.id)!;
    setCompare([first.id, next.id]);
  }
  const filterButtons = filters.map(([key, name, Icon]) => {
    const count = key === "all" ? skills.length : key === "suggested" ? recommendations.length :
      skills.filter(s => key === "mine" ? !s.is_builtin : (key === "favorites" ? prefs.favorites : prefs.recent).includes(s.id)).length;
    return <button key={key} type="button" aria-label={name} aria-pressed={key === scope && !platform}
      onClick={() => chooseFilter(key)}
      className="inline-flex h-10 items-center justify-center gap-1 border-b-2 border-transparent text-[13px] font-medium text-ink-2 aria-pressed:border-accent aria-pressed:text-accent-fg lg:justify-start lg:gap-2.5 lg:rounded-lg lg:border-b-0 lg:px-3 lg:hover:bg-subtle lg:aria-pressed:bg-accent-soft">
      <Icon size={15} className="hidden lg:block" />{name}
      <span className="ml-auto hidden text-xs tabular-nums lg:inline">{count}</span>
    </button>;
  });
  const platformOptions = Object.entries(platforms).map(([value, meta]) => ({
    value, label: meta.label, count: skills.filter(s => s.platform === value).length,
  }));

  return (
    <dialog ref={dialog} aria-label="写作技能库" onCancel={e => {
      if (compare) { e.preventDefault(); setCompare(null); }
      else if (mobileBack && window.innerWidth < 768) { e.preventDefault(); setDetail(false); }
      else onClose();
    }} onClick={e => { if (e.target === e.currentTarget) onClose(); }}
      className="m-auto h-[min(744px,94dvh)] w-[min(1152px,96vw)] max-w-none overflow-hidden rounded-xl bg-surface p-0 text-ink shadow-2xl backdrop:bg-black/35">
      <div className="flex h-full min-w-0 flex-col">
        <div className="flex shrink-0 items-center justify-between gap-1 border-b border-line px-3 py-2.5 md:px-5">
          <h2 className="text-sm font-semibold sm:text-base">{compare ? "对比示例" : "写作技能库"}</h2>
          <div className="flex items-center gap-0.5">
            {compare ? <button type="button" className={tool} onClick={() => setCompare(null)}><ArrowLeft size={14} />返回</button> : <>
              {samples.length > 1 && <button type="button" onClick={compareExamples} className={tool} aria-label="对比示例"><Columns2 size={15} /><span className="hidden min-[360px]:inline">对比</span></button>}
              <button type="button" onClick={() => onManage("import")} className={tool}><Upload size={15} className="hidden sm:block" />导入</button>
              <button type="button" onClick={() => onManage("new")} className={tool}><Plus size={16} className="hidden sm:block" />新建</button>
            </>}
            <button type="button" aria-label="关闭技能库" onClick={onClose} className="tool-button"><X size={17} /></button>
          </div>
        </div>
        {compare ? (
          <section className="min-h-0 flex-1 overflow-y-auto overscroll-contain bg-subtle p-3 md:p-6">
            <p className="mb-4 text-[13px] leading-6 text-ink-2">切换两侧的技能，比较开头、篇幅和结构。内置示例选用同一组虚构素材，你的稿件不会被修改。</p>
            <div className="grid items-start gap-4 md:grid-cols-2">
              {compare.map((id, i) => {
                const s = samples.find(option => option.id === id)!;
                return <div className="min-w-0 space-y-4 rounded-xl border border-line bg-surface p-4 [overflow-wrap:anywhere]" key={i}>
                  <select value={s.id} aria-label={"对比技能 " + (i + 1)}
                    className="h-11 w-full truncate rounded-lg border border-line-strong bg-surface px-2 text-sm font-semibold"
                    onChange={e => setCompare(compare.map((key, j) => i === j ? e.target.value : key))}>
                    {samples.map(choice => <option key={choice.id} value={choice.id} disabled={compare[1-i] === choice.id}>
                      {platforms[choice.platform]?.label} · {choice.name}
                    </option>)}
                  </select>
                  <Sample entry={s} />
                  <button type="button" className={primary} onClick={() => onSelect(s.id)}>使用「{s.name}」</button>
                </div>;
              })}
            </div>
          </section>
        ) : <div className="grid min-h-0 flex-1 grid-cols-1 md:grid-cols-[42%_minmax(0,1fr)] lg:grid-cols-[184px_minmax(300px,36%)_minmax(0,1fr)]">
          <nav aria-label="技能分类" className="hidden min-h-0 flex-col overflow-y-auto overscroll-contain border-r border-line bg-subtle/50 p-3 lg:flex">
            <div className="flex flex-col gap-0.5">{filterButtons}</div>
            <div className="my-3 border-t border-line px-3 pt-4 text-xs font-medium text-ink-3">发布平台</div>
            {platformOptions.map(({ value, label, count }) => (
              <button key={value} type="button" disabled={!count} aria-pressed={platform === value} onClick={() => chooseFilter("all", value)}
                className="flex min-h-10 items-center gap-2.5 rounded-lg px-3 text-[13px] font-medium text-ink-2 hover:bg-subtle disabled:opacity-50 aria-pressed:bg-accent-soft aria-pressed:text-accent-fg">
                <span className={"h-2 w-2 shrink-0 rounded-full " + platformColors[value]} />{label}
                <span className="ml-auto text-xs tabular-nums">{count}</span>
              </button>
            ))}
          </nav>
          <section className={"min-h-0 min-w-0 flex-col md:flex md:border-r md:border-line " + (mobileBack ? "hidden" : "flex")}>
            <div className="flex gap-2 px-3 pt-3 md:px-4">
              <label className="relative min-w-0 flex-1">
                <Search size={15} className="absolute left-2.5 top-3 text-ink-3" />
                <input type="search" value={query} placeholder="搜索平台、技能或写作用途" aria-label="搜索写作技能"
                  onChange={e => { setQuery(e.target.value); setRules(false); }} onKeyDown={e => {
                    if (e.nativeEvent.isComposing || !entry) return;
                    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
                      e.preventDefault();
                      moveSelection(e.key === "ArrowDown" ? 1 : -1);
                    } else if (e.key === "Enter") {
                      e.preventDefault();
                      if (window.innerWidth >= 768 && entry.enabled) onSelect(entry.id);
                      else { setActive(entry.id); setDetail(true); e.currentTarget.blur(); }
                    }
                  }} className="h-10 w-full rounded-lg border border-line-strong bg-surface pl-8 pr-2 text-sm" />
              </label>
              <select aria-label="按平台筛选" value={platform} onChange={e => chooseFilter("all", e.target.value)}
                className="h-10 max-w-28 rounded-lg border border-line-strong bg-surface px-1 text-xs lg:hidden">
                <option value="">所有平台</option>
                {platformOptions.map(({value, label, count}) => <option key={value} value={value}>{label} ({count})</option>)}
              </select>
            </div>
            <div className="grid grid-cols-5 border-b border-line px-2 lg:hidden">{filterButtons}</div>
            <div className="hidden items-center justify-between border-b border-line px-4 py-3 text-xs text-ink-3 lg:flex">
              <span>{platform ? platforms[platform]?.label : filters.find(f => f[0] === scope)?.[1]} · {visible.length} 个技能</span>
              <span>{scope === "suggested" ? "本机匹配" : "↑ ↓ 浏览 · 回车使用"}</span>
            </div>
            <div className="min-h-0 flex-1 overflow-y-auto overscroll-contain" ref={list}>
              {visible.map(s => {
                const favorite = prefs.favorites.includes(s.id);
                return <div key={s.id} className={"flex items-center gap-1 border-b border-l-[3px] border-b-line px-2 md:px-3 " +
                  (s.id === entry.id ? "border-l-accent bg-accent-soft" : "border-l-transparent hover:bg-subtle")}>
                  <button type="button" aria-pressed={entry.id === s.id} onClick={() => { setActive(s.id); setRules(false); setDetail(true); }}
                    className="min-w-0 flex-1 py-3 text-left">
                    <span className="flex flex-wrap items-center gap-x-1.5 text-[11px] text-ink-3">
                      <span className="font-medium">{platforms[s.platform]?.label || s.platform}</span>
                      <span>· {s.rules_json?.max_length || 1500} 字内</span>
                      {!s.is_builtin && <span>自定义</span>}
                      {s.id === current?.id && <span className="font-semibold text-accent-fg">使用中</span>}
                      {prefs.defaults[s.platform] === s.id && <span>默认</span>}
                      {!s.enabled && <span>已停用</span>}
                    </span>
                    <span className="mt-1 block truncate text-[14px] font-semibold">{s.name}</span>
                    <span className="mt-1 block truncate text-xs text-ink-2">{scope === "suggested" ? reasons.get(s.id) : s.description || s.tone || s.target_audience}</span>
                  </button>
                  <div className="flex items-center">
                    <button type="button" aria-pressed={favorite} aria-label={(favorite ? "取消收藏 " : "收藏 ") + s.name}
                      onClick={() => toggleFavorite(s.id)} className="tool-button">
                      <Star size={16} className={favorite ? "fill-amber-400 text-amber-500" : "text-ink-3"} />
                    </button>
                    <button type="button" aria-label={"直接使用 " + s.name} disabled={!s.enabled} onClick={() => onSelect(s.id)}
                      className="h-9 rounded-lg px-1.5 text-xs font-semibold text-accent-fg disabled:opacity-40 md:hidden">使用</button>
                  </div>
                </div>;
              })}
              {!entry && <div className="px-4 py-12 text-center text-sm text-ink-3">
                {query || platform ? "没有匹配的技能" : scope === "mine" ? "还没有个人技能" : scope === "favorites" ? "还没有收藏" : "暂无使用记录"}
                <button type="button" className="mx-auto mt-3 block text-accent-fg" onClick={() => { setQuery(""); chooseFilter("all"); }}>查看全部</button>
              </div>}
            </div>
          </section>
          {!entry && <div className="hidden place-items-center p-8 text-sm text-ink-3 md:grid">试试其他关键词，或查看全部技能</div>}
          {entry && <section key={entry.id} className={"min-h-0 min-w-0 flex-col bg-subtle/40 md:flex " + (mobileBack ? "flex" : "hidden")}>
            <div className="min-h-0 flex-1 space-y-3 overflow-y-auto overscroll-contain p-4 text-[13px] leading-6 text-ink-2 [overflow-wrap:anywhere] md:px-5">
              <button type="button" className="text-sm text-accent-fg md:hidden" onClick={() => setDetail(false)}>‹ 返回技能列表</button>
              <div>
                <div className="flex items-center justify-between gap-3">
                  <span className="text-xs text-ink-3">{platforms[entry.platform]?.label} · {entry.is_builtin ? "内置" : "自定义"}</span>
                  <div className="flex flex-wrap items-center justify-end gap-3 text-xs text-accent-fg">
                    {refUrl?.startsWith("https://github.com/") && <a href={refUrl} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-xs text-accent-fg">参考原作 <ArrowUpRight size={13} /></a>}
                    <button type="button" className="inline-flex items-center gap-1" onClick={() => onExport(entry)}>
                      <Download size={13} />下载技能
                    </button>
                  </div>
                </div>
                <h3 className="mt-2 text-xl font-semibold leading-7 text-ink">{entry.name}</h3>
                <p className="mt-2">{entry.description}</p>
              </div>
              {reasons.has(entry.id) && <p className="flex items-center gap-2 rounded-lg bg-accent-soft px-3 py-2 text-xs text-accent-fg">
                <Sparkles size={14} className="shrink-0" />{reasons.get(entry.id)}
              </p>}
              {!!entry.example_output.trim() && <div className="flex items-center gap-5 border-b border-line">
                {["成稿示例", "写作规则"].map((label, index) => <button key={label} type="button" aria-pressed={rules === !!index}
                  onClick={() => setRules(!!index)}
                  className="border-b-2 border-transparent py-2 text-sm font-semibold aria-pressed:border-accent aria-pressed:text-accent-fg">{label}</button>)}
              </div>}
              {!rules && entry.example_output.trim() ? <Sample entry={entry} /> : <>
                <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
                  <dt className="text-ink-3">目标读者</dt><dd>{entry.target_audience || "不限"}</dd>
                  <dt className="text-ink-3">语气</dt><dd>{entry.tone || "不限"}</dd>
                  <dt className="text-ink-3">目标篇幅</dt><dd>{entry.rules_json?.max_length || 1500} 字以内</dd>
                </dl>
                {entry.output_structure && <div><h4 className="mb-1.5 font-semibold text-ink">输出结构</h4><p className="whitespace-pre-line">{entry.output_structure}</p></div>}
                <details open={!entry.is_builtin}>
                  <summary className="cursor-pointer font-semibold text-ink">写作指令</summary>
                  <p className="mt-1 whitespace-pre-wrap">{entry.system_prompt}</p>
                </details>
                <details>
                  <summary className="cursor-pointer font-semibold text-ink">素材与用词规则</summary>
                  <p className="mt-1">
                    {entry.rules_json.include_sources !== false ? "附原文链接" : "不附链接"} · {entry.rules_json.include_opinions !== false ? "可引用署名评论" : "不引用评论"} · {entry.rules_json.include_repo_metrics !== false ? "可用仓库数据" : "不含仓库数据"}
                  </p>
                  {!!entry.rules_json.banned_words?.length && <p>禁用词　{entry.rules_json.banned_words.join("、")}</p>}
                  {!!entry.rules_json.hashtags?.length && <p>推荐标签　{entry.rules_json.hashtags.join(" ")}</p>}
                </details>
              </>}
            </div>
            <div className="shrink-0 space-y-2 border-t border-line bg-surface p-3 md:p-4">
              <label className="inline-flex items-center gap-2 text-xs text-ink-2">
                <input type="checkbox" disabled={!entry.enabled} checked={isDefault} className="accent-accent"
                  onChange={() => onPrefs({ ...prefs, defaults: { ...prefs.defaults, [entry.platform]: isDefault ? "" : entry.id } })} />
                设为{platforms[entry.platform]?.label}默认技能
              </label>
              <div className="flex flex-wrap items-center justify-between gap-1">
                <button type="button" className={tool} onClick={() => onManage(entry.is_builtin ? "copy" : "edit", entry)}>
                  {entry.is_builtin ? <><Copy size={15} />复制到我的技能</> : <><Pencil size={15} />编辑技能</>}
                </button>
                <button type="button" className={primary} disabled={!entry.enabled} onClick={() => onSelect(entry.id)}>
                  {entry.id === current?.id && <Check size={15} />}使用此技能
                </button>
              </div>
            </div>
          </section>}
        </div>}
      </div>
    </dialog>
  );
}
