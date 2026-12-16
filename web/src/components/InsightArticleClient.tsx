"use client";

import { useState } from "react";
import { PageLink as Link, usePageNavigation } from "@/components/PageNavigation";
import {
  ArrowLeft,
  ArrowUpRight,
  BookOpen,
  Check,
  Clock,
  Copy,
  Download,
  ExternalLink,
  Layers3,
  LoaderCircle,
  Newspaper,
  PenLine,
  Sparkles,
  Zap,
} from "lucide-react";
import { usePersonalAI } from "@/components/PersonalAI";
import { WritingPreview } from "@/components/WritingPreview";
import {
  ADMIN_BASE,
  CREDIBILITY_META,
  PUBLIC_SITE,
  apiFetch,
  formatRelativeTime,
} from "@/lib/api";
import type { DeepInsightDetailResponse } from "@/lib/types";

export function InsightArticleClient({
  initialDetail,
}: {
  initialDetail: DeepInsightDetailResponse;
}) {
  const { push } = usePageNavigation();
  const personalAI = usePersonalAI();

  const [detail, setDetail] = useState<DeepInsightDetailResponse>(initialDetail);
  const [generating, setGenerating] = useState(false);
  const [personalMarkdown, setPersonalMarkdown] = useState<string>("");
  const [copied, setCopied] = useState(false);
  const [message, setMessage] = useState<{ ok: boolean; text: string } | null>(null);

  const { article } = detail;
  const cred = CREDIBILITY_META[detail.credibility_status] || CREDIBILITY_META.unverified;

  async function handleCopyMarkdown() {
    const md = personalMarkdown || article.markdown;
    try {
      await navigator.clipboard.writeText(md);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      window.prompt("请手动复制 Markdown：", md);
    }
  }

  function handleDownloadMarkdown() {
    const md = personalMarkdown || article.markdown;
    const blob = new Blob([md], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `aihot-insight-${detail.slug || detail.event_id}.md`;
    a.click();
    URL.revokeObjectURL(url);
  }

  async function handleAdminGenerateAI() {
    setGenerating(true);
    setMessage(null);
    try {
      const res = await apiFetch(`/api/insights/${detail.event_id}/generate`, {
        method: "POST",
      });
      const out = await res.json().catch(() => ({}));
      if (!res.ok) {
        setMessage({ ok: false, text: out.detail || "生成失败，请检查平台 AI 配置。" });
        return;
      }
      setDetail(out);
      setMessage({ ok: true, text: "已使用平台 AI 重新撰写五段式深度解读长文。" });
    } catch {
      setMessage({ ok: false, text: "请求异常，请稍后重试。" });
    } finally {
      setGenerating(false);
    }
  }

  async function handlePersonalAIRewrite() {
    if (!personalAI.configured || generating) return;
    setGenerating(true);
    setMessage(null);
    try {
      const material = {
        title: article.title,
        key_numbers: article.key_numbers,
        sections: article.sections,
        express_refs: article.express_refs.map((e) => ({
          author: `${e.author_name} (@${e.author_handle})`,
          text: e.text_zh,
        })),
        sources: article.sources,
      };
      const md = await personalAI.generate(
        "你是一位严肃科技媒体主笔。请仅基于提供的核实报道、一手速递与社区反馈，重写出一篇可直接发表的五段式 Markdown 深度解读长文（使用 ## 一、... 小标题），保留所有关键数字与 @作者 归因，严禁虚构事实或使用夸张标题党。",
        JSON.stringify(material)
      );
      setPersonalMarkdown(md);
      setMessage({ ok: true, text: `已由个人 AI (${personalAI.model}) 在本地会话完成长文精撰。` });
    } catch (err) {
      setMessage({ ok: false, text: err instanceof Error ? err.message : "个人 AI 生成失败" });
    } finally {
      setGenerating(false);
    }
  }

  function sendArticleToStudio(skillSlug: string) {
    const bodyText = personalMarkdown || article.sections.map((s) => `## ${s.heading}\n${s.body_md}`).join("\n\n");
    const urls = Array.from(
      new Set([
        ...article.sources.map((s) => s.url),
        ...article.express_refs.map((e) => e.canonical_url),
      ].filter((u) => /^https?:\/\//i.test(u)))
    ).slice(0, 12);

    try {
      const key = crypto.randomUUID();
      sessionStorage.setItem(
        "aihot.studio.brief.v1." + key,
        JSON.stringify({
          title: article.title,
          text: bodyText,
          urls,
          missing: [],
          count: 1,
          sourceLabel: "深度解读完整长文",
          createdAt: Date.now(),
          admin: Boolean(ADMIN_BASE),
        })
      );
      push(`/studio?brief=${encodeURIComponent(key)}&skill=${encodeURIComponent(skillSlug)}`);
    } catch {
      push(`/studio?event=${encodeURIComponent(detail.event_id)}&skill=${encodeURIComponent(skillSlug)}`);
    }
  }

  return (
    <div className="space-y-5">
      {/* Top Breadcrumb & Action Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3 text-xs font-medium text-ink-2">
          <Link href="/insights" className="inline-flex items-center gap-1.5 hover:text-accent-fg">
            <ArrowLeft size={15} />
            返回深度解读列表
          </Link>
          <span className="text-ink-3">/</span>
          <Link href={`/events/${detail.event_id}`} className="hover:text-accent-fg">
            查看原始聚合时间线
          </Link>
          {detail.in_daily_brief && (
            <>
              <span className="text-ink-3">/</span>
              <Link href="/digest" className="inline-flex items-center gap-1 text-amber-700 hover:underline dark:text-amber-300">
                <Newspaper size={13} />
                已入选 AI 日报
              </Link>
            </>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => void handleCopyMarkdown()}
            className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-line bg-surface px-3 text-xs font-medium text-ink-2 hover:border-accent hover:text-accent-fg"
          >
            {copied ? <Check size={13} /> : <Copy size={13} />}
            {copied ? "已复制 Markdown" : "复制 Markdown"}
          </button>
          <button
            type="button"
            onClick={handleDownloadMarkdown}
            className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-line bg-surface px-3 text-xs font-medium text-ink-2 hover:border-accent hover:text-accent-fg"
          >
            <Download size={13} />
            导出 .md
          </button>

          {!PUBLIC_SITE ? (
            <button
              type="button"
              disabled={generating}
              onClick={() => void handleAdminGenerateAI()}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-accent bg-accent-soft px-3 text-xs font-semibold text-accent-fg hover:brightness-95 disabled:opacity-50"
            >
              {generating ? <LoaderCircle size={13} className="animate-spin" /> : <Sparkles size={13} />}
              {generating ? "撰写中…" : "AI 深度精撰"}
            </button>
          ) : personalAI.configured ? (
            <button
              type="button"
              disabled={generating}
              onClick={() => void handlePersonalAIRewrite()}
              className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-accent bg-accent-soft px-3 text-xs font-semibold text-accent-fg hover:brightness-95 disabled:opacity-50"
            >
              {generating ? <LoaderCircle size={13} className="animate-spin" /> : <Sparkles size={13} />}
              {generating ? "撰写中…" : `个人 AI (${personalAI.model}) 精撰`}
            </button>
          ) : null}

          <button
            type="button"
            onClick={() => sendArticleToStudio("wechat-deep-article")}
            className="inline-flex h-8 items-center gap-1.5 rounded-lg bg-accent px-3.5 text-xs font-semibold text-white shadow-action hover:brightness-95"
          >
            <PenLine size={13} />
            带入发帖工坊编辑发布
          </button>
        </div>
      </div>

      {message && (
        <p
          role="status"
          className={`rounded-xl border px-4 py-2.5 text-xs ${
            message.ok
              ? "border-emerald-600/30 bg-emerald-500/10 text-emerald-800 dark:text-emerald-300"
              : "border-rose-500/30 bg-rose-500/10 text-rose-700 dark:text-rose-300"
          }`}
        >
          {message.text}
        </p>
      )}

      {/* Main Article + Sticky Right TOC & Citations */}
      <div className="grid grid-cols-1 items-start gap-6 lg:grid-cols-[minmax(0,1fr)_320px]">
        <article className="page-panel p-6 sm:p-9">
          {/* Article Header */}
          <header className="border-b border-line pb-6">
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className={`rounded border px-2 py-0.5 font-medium ${cred.badgeClass}`}>
                {cred.label}
              </span>
              <span className="rounded bg-subtle px-2 py-0.5 text-ink-2">
                {detail.category_label}
              </span>
              <span className="inline-flex items-center gap-1 text-ink-3">
                <Clock size={13} />约 {article.reading_minutes} 分钟阅读 · {article.word_count} 字
              </span>
              <span className="text-ink-3">· {detail.source_count} 个核查信源</span>
              <span className="ml-auto text-ink-3">{formatRelativeTime(detail.last_activity_at)}</span>
            </div>

            <h1 className="mt-4 font-editorial text-2xl font-bold leading-tight text-ink sm:text-3xl">
              {article.title}
            </h1>

            <p className="mt-3 text-[15px] leading-7 text-ink-2">{article.subtitle}</p>

            {detail.entities.length > 0 && (
              <div className="mt-3.5 flex flex-wrap gap-2 text-xs">
                {detail.entities.map((ent) => (
                  <Link
                    key={ent}
                    href={`/entities/${encodeURIComponent(ent)}`}
                    className="rounded-md border border-line bg-subtle px-2 py-0.5 font-medium text-ink-2 hover:border-accent hover:text-accent-fg"
                  >
                    #{ent}
                  </Link>
                ))}
              </div>
            )}

            {article.key_numbers.length > 0 && (
              <div className="mt-4 rounded-xl border border-accent/25 bg-accent-soft/45 p-3.5">
                <div className="text-xs font-bold text-accent-fg">核心量化指标与关键信号</div>
                <div className="mt-2 flex flex-wrap gap-2">
                  {article.key_numbers.map((num) => (
                    <span
                      key={num}
                      className="rounded-md border border-accent/30 bg-surface px-2.5 py-1 font-mono-num text-xs font-semibold text-ink"
                    >
                      {num}
                    </span>
                  ))}
                </div>
              </div>
            )}
          </header>

          {/* Article Body */}
          {personalMarkdown ? (
            <div className="reading-prose mt-7">
              <WritingPreview content={personalMarkdown} />
            </div>
          ) : (
            <div className="mt-7 space-y-8">
              {article.sections.map((sec, idx) => (
                <section key={sec.id} id={sec.id} className="scroll-mt-24 space-y-3">
                  <h2 className="flex items-center gap-2.5 font-editorial text-xl font-bold text-ink">
                    <span className="grid h-7 w-7 shrink-0 place-items-center rounded-lg bg-accent-soft font-mono-num text-xs font-bold text-accent-fg">
                      0{idx + 1}
                    </span>
                    {sec.heading}
                  </h2>
                  <div className="reading-prose text-ink-2">
                    <WritingPreview content={sec.body_md} />
                  </div>
                </section>
              ))}
            </div>
          )}

          {/* Bottom Multi-Channel Creation Bar */}
          <footer className="mt-10 rounded-xl border border-line bg-subtle/75 p-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="text-xs">
                <strong className="block text-sm text-ink">将本篇深度解读转化为多平台成品稿</strong>
                <span className="text-ink-2">自动携带本文核实事实、一手速递引用与原始链接进入发帖工坊，支持配图卡片生成。</span>
              </div>
              <div className="flex flex-wrap gap-2 text-xs">
                <button
                  type="button"
                  onClick={() => sendArticleToStudio("wechat-deep-article")}
                  className="inline-flex h-8 items-center gap-1 rounded-lg bg-accent px-3 font-semibold text-white hover:brightness-95"
                >
                  <PenLine size={13} />
                  微信公众号长文
                </button>
                <button
                  type="button"
                  onClick={() => sendArticleToStudio("x-hot-thread")}
                  className="inline-flex h-8 items-center gap-1 rounded-lg border border-line-strong bg-surface px-3 font-semibold text-ink hover:border-accent hover:text-accent-fg"
                >
                  <Layers3 size={13} />
                  X 深度串帖
                </button>
                <button
                  type="button"
                  onClick={() => sendArticleToStudio("toutiao-article")}
                  className="inline-flex h-8 items-center gap-1 rounded-lg border border-line-strong bg-surface px-3 font-semibold text-ink hover:border-accent hover:text-accent-fg"
                >
                  <BookOpen size={13} />
                  今日头条解读
                </button>
              </div>
            </div>
          </footer>
        </article>

        {/* Right Sticky Sidebar: TOC + Linked Express Posts + Raw Sources + Related */}
        <aside className="space-y-4 lg:sticky lg:top-[86px]">
          {/* TOC */}
          {!personalMarkdown && article.toc.length > 0 && (
            <nav aria-label="解读文章目录" className="page-panel p-4">
              <h2 className="text-xs font-bold uppercase tracking-wider text-ink-3">文章目录</h2>
              <ol className="mt-2.5 space-y-1.5 text-xs">
                {article.toc.map((item, idx) => (
                  <li key={item.id}>
                    <a
                      href={`#${item.id}`}
                      className="flex items-center gap-2 rounded-md px-2 py-1.5 font-medium text-ink-2 transition hover:bg-subtle hover:text-accent-fg"
                    >
                      <span className="font-mono-num text-ink-3">0{idx + 1}</span>
                      <span className="truncate">{item.heading}</span>
                    </a>
                  </li>
                ))}
              </ol>
            </nav>
          )}

          {/* Linked First-Hand Express Posts */}
          {article.express_refs.length > 0 && (
            <section className="page-panel p-4">
              <div className="flex items-center justify-between">
                <h2 className="flex items-center gap-1.5 text-xs font-bold text-ink">
                  <Zap size={14} className="text-accent-fg" />
                  关联一手速递 ({article.express_refs.length})
                </h2>
                <Link href="/express" className="text-[11px] text-accent-fg hover:underline">
                  全部速递
                </Link>
              </div>
              <div className="mt-3 space-y-2.5 text-xs">
                {article.express_refs.map((ep) => (
                  <div key={ep.id} className="rounded-lg border border-line bg-subtle/60 p-2.5">
                    <div className="flex items-center justify-between gap-2">
                      <Link
                        href={`/express?post=${encodeURIComponent(ep.id)}`}
                        className="truncate font-semibold text-ink hover:text-accent-fg"
                      >
                        {ep.author_name} (@{ep.author_handle})
                      </Link>
                      <a
                        href={ep.canonical_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="shrink-0 text-ink-3 hover:text-accent-fg"
                        title="查看原帖"
                      >
                        <ArrowUpRight size={13} />
                      </a>
                    </div>
                    <p className="mt-1 line-clamp-3 leading-5 text-ink-2">{ep.text_zh}</p>
                  </div>
                ))}
              </div>
            </section>
          )}

          {/* Primary Sources Verification */}
          {article.sources.length > 0 && (
            <section className="page-panel p-4">
              <h2 className="text-xs font-bold text-ink">原始资料与出处核查 ({article.sources.length})</h2>
              <ul className="mt-2.5 space-y-2 text-xs">
                {article.sources.map((src, idx) => (
                  <li key={idx} className="border-b border-line/60 pb-2 last:border-b-0 last:pb-0">
                    <a
                      href={src.url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="group flex items-start justify-between gap-2 text-ink-2 hover:text-accent-fg"
                    >
                      <span className="line-clamp-2 font-medium">{src.label}</span>
                      <ExternalLink size={12} className="mt-0.5 shrink-0 opacity-70 group-hover:opacity-100" />
                    </a>
                    <div className="mt-0.5 text-[11px] text-ink-3">
                      {src.source_name} · {src.role}
                    </div>
                  </li>
                ))}
              </ul>
            </section>
          )}

          {/* Related Deep Insights */}
          {detail.related_insights.length > 0 && (
            <section className="page-panel p-4">
              <h2 className="text-xs font-bold text-ink">相关深度解读推荐</h2>
              <div className="mt-2.5 space-y-2 text-xs">
                {detail.related_insights.map((rel) => (
                  <Link
                    key={rel.event_id}
                    href={`/insights/${rel.event_id}`}
                    className="block rounded-lg border border-line/70 p-2.5 transition hover:border-accent"
                  >
                    <div className="font-semibold text-ink">{rel.title}</div>
                    <div className="mt-1 text-[11px] text-ink-3">
                      {rel.category_label} · {rel.credibility_label}
                    </div>
                  </Link>
                ))}
              </div>
            </section>
          )}
        </aside>
      </div>
    </div>
  );
}
