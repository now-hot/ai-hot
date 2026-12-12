"use client";

import { useEffect, useState } from "react";
import { BookMarked, Check, Copy, Download, FileText, Sparkles } from "lucide-react";
import { apiFetch, PUBLIC_SITE, formatRelativeTime } from "@/lib/api";
import type { DigestRecord } from "@/lib/types";

const LOCAL_DIGESTS = "aihot.digests.v1";

const PERIOD_OPTIONS = [
  { id: "4h", label: "4 小时快报", hours: 4 },
  { id: "daily", label: "每日简报 (24h)", hours: 24 },
  { id: "weekly", label: "每周回顾 (7天)", hours: 168 },
] as const;

export function DigestClient({ initialDigests }: { initialDigests: DigestRecord[] }) {
  const [digests, setDigests] = useState<DigestRecord[]>(initialDigests);
  const [selectedId, setSelectedId] = useState<string>(initialDigests[0]?.id || "");
  const [periodType, setPeriodType] = useState<"4h" | "daily" | "weekly">("daily");
  const [useAi, setUseAi] = useState(!PUBLIC_SITE);
  const [generating, setGenerating] = useState(false);
  const [archiving, setArchiving] = useState(false);
  const [copied, setCopied] = useState(false);
  const [notice, setNotice] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  const activeDigest = digests.find((d) => d.id === selectedId) || digests[0] || null;

  useEffect(() => {
    if (!PUBLIC_SITE) return;
    try {
      const stored = JSON.parse(localStorage.getItem(LOCAL_DIGESTS) || "[]");
      if (Array.isArray(stored)) setDigests(stored.filter((d) => d?.id && typeof d.markdown_content === "string"));
    } catch {
      setNotice({ type: "err", text: "无法读取此浏览器中的简报。" });
    }
  }, []);

  async function handleGenerate() {
    setGenerating(true);
    setNotice(null);
    const chosen = PERIOD_OPTIONS.find((p) => p.id === periodType) || PERIOD_OPTIONS[1];
    try {
      const res = await apiFetch("/api/digests/generate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          period_type: chosen.id,
          window_hours: chosen.hours,
          limit: chosen.id === "4h" ? 8 : 14,
          use_ai: useAi,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        setNotice({ type: "err", text: typeof data.detail === "string" ? data.detail : "生成简报失败" });
        return;
      }
      const next = [data, ...digests.filter((d) => d.id !== data.id)];
      setDigests(next);
      setSelectedId(data.id);
      if (PUBLIC_SITE) {
        try {
          localStorage.setItem(LOCAL_DIGESTS, JSON.stringify(next));
        } catch {
          setNotice({ type: "err", text: "简报已生成，但无法在此浏览器保存，请下载备份。" });
          return;
        }
      }
      setNotice({
        type: "ok",
        text: `已生成「${data.title}」（收录 ${data.event_count} 起新闻事件 + 热门社区观点${
          data.ai_enhanced ? "，已附 AI 头条与趋势观察" : "，纯确定性事实版"
        }）。`,
      });
    } catch {
      setNotice({ type: "err", text: "无法连接后端服务" });
    } finally {
      setGenerating(false);
    }
  }

  async function handleArchive() {
    if (!activeDigest) return;
    setArchiving(true);
    setNotice(null);
    try {
      const res = await apiFetch(`/api/digests/${activeDigest.id}/archive-glean`, { method: "POST" });
      const data = await res.json();
      if (!res.ok) {
        setNotice({ type: "err", text: data.detail || "推送知拾失败，请先在「AI 与知拾」配置写入令牌" });
        return;
      }
      setDigests((prev) =>
        prev.map((d) => (d.id === activeDigest.id ? { ...d, glean_archive: data.archive } : d))
      );
      setNotice({
        type: "ok",
        text: `简报已${data.archive?.action === "updated" ? "同步更新" : "新建归档"}至知拾（docId: ${data.archive?.document_id}）。`,
      });
    } catch {
      setNotice({ type: "err", text: "网络请求异常" });
    } finally {
      setArchiving(false);
    }
  }

  async function handleCopy() {
    if (!activeDigest) return;
    await navigator.clipboard.writeText(activeDigest.markdown_content);
    setCopied(true);
    setTimeout(() => setCopied(false), 1800);
  }

  function handleDownload() {
    if (!activeDigest) return;
    const blob = new Blob([activeDigest.markdown_content], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `aihot-${activeDigest.period_type || "daily"}-${activeDigest.digest_date}.md`;
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-col justify-between gap-4 rounded-2xl border border-line bg-surface p-5 shadow-card sm:flex-row sm:items-center">
        <div>
          <h1 className="text-xl font-bold text-ink">多周期 AI 情报简报</h1>
          <p className="mt-1 text-xs text-ink-2">
            {PUBLIC_SITE
              ? "重点事件速览与社区观点热议 · 简报仅保存在此浏览器"
              : "融合 ClawFeed 4h/日/周节奏与 AI Daily Digest 结构：固定包含「重点事件速览」与「社区观点热议」，支持一键归档知拾"}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <div className="flex rounded-xl border border-line bg-subtle p-0.5 text-xs">
            {PERIOD_OPTIONS.map((p) => (
              <button
                key={p.id}
                type="button"
                onClick={() => setPeriodType(p.id)}
                className={`rounded-lg px-2.5 py-1.5 font-medium transition ${
                  periodType === p.id ? "bg-surface text-accent-fg shadow-card" : "text-ink-3 hover:text-ink"
                }`}
              >
                {p.label}
              </button>
            ))}
          </div>

          {!PUBLIC_SITE && (
            <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-xl border border-line bg-subtle px-2.5 py-2 text-xs text-ink-2">
              <input
                type="checkbox"
                checked={useAi}
                onChange={(e) => setUseAi(e.target.checked)}
                className="accent-sky-500"
              />
              附 AI 头条建议
            </label>
          )}

          <button
            type="button"
            disabled={generating}
            onClick={handleGenerate}
            className="inline-flex items-center gap-1.5 rounded-xl bg-sky-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-sky-500 disabled:opacity-50 dark:bg-sky-400 dark:text-slate-950 dark:hover:bg-sky-300"
          >
            <FileText className="h-3.5 w-3.5" />
            {generating ? "生成中..." : "立即生成"}
          </button>
        </div>
      </div>

      {notice && (
        <div
          className={`rounded-xl border px-4 py-2.5 text-xs ${
            notice.type === "ok"
              ? "border-emerald-300 bg-emerald-50 text-emerald-800 dark:border-emerald-500/35 dark:bg-emerald-500/10 dark:text-emerald-200"
              : "border-rose-300 bg-rose-50 text-rose-800 dark:border-rose-500/35 dark:bg-rose-500/10 dark:text-rose-200"
          }`}
        >
          {notice.text}
        </div>
      )}

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        <aside className="space-y-2 lg:col-span-4">
          {digests.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-line-strong bg-surface p-6 text-center text-xs text-ink-3">
              尚未生成简报，点击右上角「立即生成」。
            </div>
          ) : (
            digests.map((d) => (
              <button
                key={d.id}
                type="button"
                onClick={() => setSelectedId(d.id)}
                className={`w-full rounded-xl border p-3.5 text-left transition ${
                  activeDigest?.id === d.id
                    ? "border-sky-400/60 bg-accent-soft"
                    : "border-line bg-surface shadow-card hover:border-line-strong"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-semibold text-ink">{d.title}</span>
                  {d.ai_enhanced && <Sparkles className="h-3.5 w-3.5 shrink-0 text-violet-500" />}
                </div>
                <div className="font-mono-num mt-1.5 flex items-center justify-between text-[11px] text-ink-3">
                  <span>
                    {d.event_count} 起事件 · {d.window_hours}h
                  </span>
                  <span>{formatRelativeTime(d.created_at)}</span>
                </div>
              </button>
            ))
          )}
        </aside>

        <section className="lg:col-span-8">
          {activeDigest ? (
            <div className="rounded-2xl border border-line bg-surface p-5 shadow-card">
              <div className="mb-4 flex flex-wrap items-center justify-between gap-2 border-b border-line pb-3">
                <div>
                  <h2 className="text-sm font-semibold text-ink">{activeDigest.title}</h2>
                  <p className="text-[11px] text-ink-3">
                    {PUBLIC_SITE ? "Markdown 原文" : "Markdown 原文 · 可直接复制发布或幂等归档到知拾继续编辑配图"}
                  </p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    onClick={handleCopy}
                    className="inline-flex items-center gap-1 rounded-xl border border-line bg-subtle px-2.5 py-1.5 text-xs text-ink hover:border-line-strong"
                  >
                    {copied ? <Check className="h-3.5 w-3.5 text-emerald-500" /> : <Copy className="h-3.5 w-3.5" />}
                    {copied ? "已复制" : "复制 MD"}
                  </button>
                  <button
                    type="button"
                    onClick={handleDownload}
                    className="inline-flex items-center gap-1 rounded-xl border border-line bg-subtle px-2.5 py-1.5 text-xs text-ink hover:border-line-strong"
                  >
                    <Download className="h-3.5 w-3.5" />
                    下载
                  </button>
                  {!PUBLIC_SITE && (
                    <button
                      type="button"
                      disabled={archiving}
                      onClick={handleArchive}
                      className="inline-flex items-center gap-1 rounded-xl bg-sky-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-sky-500 disabled:opacity-50 dark:bg-sky-400 dark:text-slate-950"
                    >
                      <BookMarked className="h-3.5 w-3.5" />
                      {archiving ? "归档中..." : "一键归档到知拾"}
                    </button>
                  )}
                </div>
              </div>

              <pre className="max-h-[65vh] overflow-auto whitespace-pre-wrap rounded-xl border border-line bg-subtle/70 p-4 font-mono text-xs leading-relaxed text-ink">
                {activeDigest.markdown_content}
              </pre>
            </div>
          ) : (
            <div className="rounded-2xl border border-dashed border-line-strong bg-surface p-12 text-center text-xs text-ink-3">
              选择或生成一份情报简报以查看 Markdown 内容。
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
