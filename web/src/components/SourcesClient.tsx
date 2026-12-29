"use client";

import { useState } from "react";
import { AlertCircle, CheckCircle2, Clock, Download, Package, Plus, RefreshCw, Trash2 } from "lucide-react";
import { apiFetch, PUBLIC_SITE, formatRelativeTime } from "@/lib/api";
import type { SourceItem, SourceMetrics, SourcePack } from "@/lib/types";

const GROUP_LABELS: Record<string, string> = {
  all: "全部",
  official: "大厂官方",
  community: "社区观点",
  opensource: "开源与编程",
  media: "科技媒体",
  research: "学术论文",
};

export function SourcesClient({
  initialSources,
  initialMetrics,
  initialPacks,
}: {
  initialSources: SourceItem[];
  initialMetrics: SourceMetrics | null;
  initialPacks: SourcePack[];
}) {
  const [sources, setSources] = useState<SourceItem[]>(initialSources);
  const [metrics, setMetrics] = useState<SourceMetrics | null>(initialMetrics);
  const [packs, setPacks] = useState<SourcePack[]>(initialPacks);
  const [groupFilter, setGroupFilter] = useState("all");
  const [busyId, setBusyId] = useState<string | null>(null);
  const [fetchingAll, setFetchingAll] = useState(false);
  const [showAdd, setShowAdd] = useState(false);
  const [showAllHealth, setShowAllHealth] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [messageTone, setMessageTone] = useState<"info" | "error">("info");

  function showInfo(text: string) {
    setMessageTone("info");
    setMessage(text);
  }

  function showError(text: string) {
    setMessageTone("error");
    setMessage(text);
  }

  async function extractApiError(res: Response, fallback: string): Promise<string> {
    try {
      const body = await res.json();
      if (body && typeof body.detail === "string" && body.detail.trim()) {
        return body.detail.trim();
      }
      if (body && typeof body.error === "string" && body.error.trim()) {
        return body.error.trim();
      }
    } catch {
      // Non-JSON response body (e.g. proxy error page)
    }
    if (res.status === 401 || res.status === 403) {
      return `${fallback}（登录已过期或无权限，HTTP ${res.status}）`;
    }
    return `${fallback}（HTTP ${res.status}）`;
  }

  const [slug, setSlug] = useState("");
  const [name, setName] = useState("");
  const [sourceType, setSourceType] = useState("rss");
  const [url, setUrl] = useState("");
  const [groupName, setGroupName] = useState("media");
  const [contentKind, setContentKind] = useState("news");
  const [credTier, setCredTier] = useState("media");

  async function refreshAll() {
    const [sRes, mRes, pRes] = await Promise.all([
      apiFetch("/api/sources", { cache: "no-store" }),
      apiFetch("/api/sources/metrics", { cache: "no-store" }),
      apiFetch("/api/sources/packs", { cache: "no-store" }),
    ]);
    if (sRes.ok) setSources(await sRes.json());
    if (mRes.ok) setMetrics(await mRes.json());
    if (pRes.ok) setPacks(await pRes.json());
    return sRes.ok && mRes.ok && pRes.ok;
  }

  async function handleRefresh() {
    setFetchingAll(true);
    setMessage(null);
    try {
      const complete = await refreshAll();
      if (complete) {
        showInfo("监控数据已刷新。");
      } else {
        showError("部分监控数据未能刷新，请稍后重试。");
      }
    } catch {
      showError("监控数据刷新失败，请稍后重试。");
    } finally {
      setFetchingAll(false);
    }
  }

  async function handleTogglePack(pack: SourcePack) {
    setBusyId(`pack:${pack.slug}`);
    const nextEnabled = !pack.all_enabled;
    try {
      const res = await apiFetch(`/api/sources/packs/${pack.slug}/toggle?enabled=${nextEnabled}`, { method: "POST" });
      if (!res.ok) {
        showError(await extractApiError(res, `主题包「${pack.name}」切换失败`));
        return;
      }
      showInfo(`主题包「${pack.name}」已${nextEnabled ? "全部启用" : "全部停用"}。`);
      await refreshAll();
    } catch {
      showError(`主题包「${pack.name}」切换失败，请检查网络连接。`);
    } finally {
      setBusyId(null);
    }
  }

  async function handleExportSources() {
    try {
      const res = await apiFetch("/api/sources/export", { cache: "no-store" });
      if (!res.ok) {
        showError(await extractApiError(res, "导出信源配置失败"));
        return;
      }
      const data = await res.json();
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json;charset=utf-8" });
      const dlUrl = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = dlUrl;
      a.download = "aihot-sources.json";
      a.click();
      URL.revokeObjectURL(dlUrl);
    } catch {
      showError("导出信源配置失败，请稍后重试。");
    }
  }

  async function handleFetchAll() {
    setFetchingAll(true);
    showInfo("正在全量抓取已启用的新闻与观点信源...");
    try {
      const res = await apiFetch("/api/sources/fetch-all", { method: "POST" });
      if (!res.ok) {
        showError(await extractApiError(res, "全量抓取失败"));
        return;
      }
      const data = await res.json();
      const processed = Number(data?.sources_processed ?? 0);
      const fetched = Number(data?.fetched_items ?? 0);
      const added = Number(data?.new_items ?? 0);
      const errCount = Array.isArray(data?.errors) ? data.errors.length : 0;
      showInfo(
        `全量抓取完成：处理 ${processed} 个源，获取 ${fetched} 条，新增 ${added} 条，异常 ${errCount} 个。`
      );
      await refreshAll();
    } catch {
      showError("全量抓取请求失败，请检查后端服务状态。");
    } finally {
      setFetchingAll(false);
    }
  }

  async function handleFetchOne(src: SourceItem) {
    setBusyId(src.id);
    setMessage(null);
    try {
      const res = await apiFetch(`/api/sources/${src.id}/fetch`, { method: "POST" });
      if (!res.ok) {
        showError(await extractApiError(res, `${src.name} 抓取失败`));
        return;
      }
      const data = await res.json();
      if (data?.error) {
        showError(`${src.name} 抓取失败：${data.error}`);
      } else {
        showInfo(
          `${src.name} 状态：${data?.status ?? "ok"}（拉取 ${Number(data?.fetched ?? 0)} 条，新增 ${Number(data?.new_items ?? 0)} 条）。`
        );
      }
      await refreshAll();
    } catch {
      showError(`${src.name} 抓取请求失败，请检查后端服务状态。`);
    } finally {
      setBusyId(null);
    }
  }

  async function handleToggle(src: SourceItem) {
    setBusyId(src.id);
    try {
      const res = await apiFetch(`/api/sources/${src.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ enabled: !src.enabled }),
      });
      if (!res.ok) {
        showError(await extractApiError(res, `更新「${src.name}」状态失败`));
        return;
      }
      await refreshAll();
    } catch {
      showError(`更新「${src.name}」状态失败，请检查网络连接。`);
    } finally {
      setBusyId(null);
    }
  }

  async function handleProfileChange(src: SourceItem, nextProfile: string) {
    setBusyId(src.id);
    try {
      const res = await apiFetch(`/api/sources/${src.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ profile: nextProfile }),
      });
      if (!res.ok) {
        showError(await extractApiError(res, `修改「${src.name}」档案失败`));
        return;
      }
      showInfo(`已将「${src.name}」绑定至 ${nextProfile} 档案。`);
      await refreshAll();
    } catch {
      showError(`修改「${src.name}」档案失败，请检查网络连接。`);
    } finally {
      setBusyId(null);
    }
  }

  async function handleDelete(src: SourceItem) {
    if (!confirm(`确认删除信源「${src.name}」及其原始采集记录？`)) return;
    setBusyId(src.id);
    try {
      const res = await apiFetch(`/api/sources/${src.id}`, { method: "DELETE" });
      if (!res.ok) {
        showError(await extractApiError(res, `删除「${src.name}」失败`));
        return;
      }
      showInfo(`已删除信源「${src.name}」。`);
      await refreshAll();
    } catch {
      showError(`删除「${src.name}」失败，请检查网络连接。`);
    } finally {
      setBusyId(null);
    }
  }

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setMessage(null);
    try {
      const res = await apiFetch("/api/sources", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          slug: slug.trim(),
          name: name.trim(),
          source_type: sourceType,
          url: url.trim(),
          group_name: groupName,
          content_kind: contentKind,
          credibility_tier: credTier,
        }),
      });
      if (!res.ok) {
        showError(await extractApiError(res, "新增信源失败"));
        return;
      }
      const data = await res.json();
      setSlug("");
      setName("");
      setUrl("");
      setShowAdd(false);
      showInfo(`已新增信源「${data.name}」，可点击右侧按钮立即测试抓取。`);
      await refreshAll();
    } catch {
      showError("新增信源请求失败，请检查网络连接。");
    }
  }

  const visible = groupFilter === "all" ? sources : sources.filter((s) => s.group_name === groupFilter);
  const healthBySourceId = new Map((metrics?.sources_health || []).map((item) => [item.source_id, item]));
  const summary = metrics?.health_summary;
  const enabledCount = summary ? summary.enabled : sources.filter((s) => s.enabled).length;
  const healthyCount = summary
    ? summary.healthy
    : sources.filter((s) => s.enabled && s.consecutive_failures === 0 && s.last_success_at).length;
  const failingCount = summary
    ? summary.failing
    : sources.filter((s) => s.enabled && s.consecutive_failures >= 3).length;
  const warningCount = summary
    ? summary.warning
    : sources.filter((s) => s.enabled && s.consecutive_failures > 0 && s.consecutive_failures < 3).length;
  const pendingCount = summary
    ? summary.pending
    : sources.filter((s) => s.enabled && s.consecutive_failures === 0 && !s.last_success_at).length;
  const abnormalCount = failingCount + warningCount;

  return (
    <div className="space-y-5">
      <div className="page-heading">
        <div>
          <div className="text-xs font-semibold text-accent-fg">平台管理</div>
          <h1 className="mt-2 text-[26px] font-bold leading-tight text-ink">信源监控</h1>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {!PUBLIC_SITE && (
            <>
              <button
                type="button"
                onClick={handleExportSources}
                className="inline-flex items-center gap-1.5 rounded-xl border border-line bg-subtle px-3 py-2 text-xs font-medium text-ink-2 hover:text-ink"
              >
                <Download className="h-3.5 w-3.5" />
                导出 JSON
              </button>
              <button
                type="button"
                onClick={() => setShowAdd((v) => !v)}
                className="inline-flex items-center gap-1.5 rounded-xl border border-line bg-subtle px-3 py-2 text-xs font-medium text-ink hover:border-line-strong"
              >
                <Plus className="h-3.5 w-3.5" />
                新增信源
              </button>
            </>
          )}
          <button
            type="button"
            disabled={fetchingAll}
            onClick={PUBLIC_SITE ? handleRefresh : handleFetchAll}
            className="inline-flex items-center gap-1.5 rounded-xl bg-sky-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-sky-500 disabled:opacity-50 dark:bg-sky-400 dark:text-slate-950 dark:hover:bg-sky-300"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${fetchingAll ? "animate-spin" : ""}`} />
            {PUBLIC_SITE
              ? fetchingAll ? "刷新中..." : "刷新数据"
              : fetchingAll ? "抓取中..." : "全量立即抓取"}
          </button>
        </div>
      </div>

      {/* Source Packs Grid (ClawFeed-inspired) */}
      {packs.length > 0 && (
        <section className="space-y-2.5">
          <h2 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-ink-3">
            <Package className="h-3.5 w-3.5 text-accent" />
            {PUBLIC_SITE ? "主题信源包" : "主题信源包（Source Packs · 一键订阅/暂停）"}
          </h2>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
            {packs.map((pack) => (
              <div
                key={pack.slug}
                className="flex flex-col justify-between rounded-xl border border-line bg-surface p-3.5 shadow-card"
              >
                <div>
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-semibold text-ink">{pack.name}</span>
                    <span className="font-mono-num text-[11px] text-ink-3">
                      {pack.enabled_sources}/{pack.total_sources}
                    </span>
                  </div>
                  <p className="mt-1.5 line-clamp-2 text-[11px] leading-relaxed text-ink-2">
                    {pack.description}
                  </p>
                </div>
                {!PUBLIC_SITE && (
                  <button
                    type="button"
                    disabled={busyId === `pack:${pack.slug}`}
                    onClick={() => handleTogglePack(pack)}
                    className={`mt-3 w-full rounded-lg border py-1.5 text-[11px] font-medium transition ${
                      pack.all_enabled
                        ? "border-emerald-300 bg-emerald-50 text-emerald-800 hover:bg-emerald-100 dark:border-emerald-500/35 dark:bg-emerald-500/15 dark:text-emerald-300"
                        : "border-line bg-subtle text-ink-2 hover:border-line-strong hover:text-ink"
                    }`}
                  >
                    {pack.all_enabled ? "已全部启用 · 点此暂停" : "一键启用整包"}
                  </button>
                )}
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Health & Operational Metrics summary */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-5">
        <div className="rounded-xl border border-line bg-surface p-3.5 shadow-card">
          <div className="text-[11px] text-ink-3">已启用信源</div>
          <div className="font-mono-num mt-1 text-2xl font-bold text-ink">
            {enabledCount} <span className="text-xs font-normal text-ink-3">/ {sources.length}</span>
          </div>
        </div>
        <div className="rounded-xl border border-line bg-surface p-3.5 shadow-card">
          <div className="text-[11px] text-ink-3">运行健康</div>
          <div className="font-mono-num mt-1 text-2xl font-bold text-emerald-600 dark:text-emerald-300">
            {healthyCount}
            {pendingCount > 0 && (
              <span className="ml-1.5 text-[11px] font-normal text-ink-3">待首抓 {pendingCount}</span>
            )}
          </div>
        </div>
        <div className="rounded-xl border border-line bg-surface p-3.5 shadow-card">
          <div className="text-[11px] text-ink-3">异常待排查</div>
          <div className="font-mono-num mt-1 text-2xl font-bold text-amber-600 dark:text-amber-300">
            {abnormalCount}
            {abnormalCount > 0 && (
              <span className="ml-1.5 text-[11px] font-normal text-ink-3">
                失败 {failingCount} · 波动 {warningCount}
              </span>
            )}
          </div>
        </div>
        <div className="rounded-xl border border-line bg-surface p-3.5 shadow-card">
          <div className="text-[11px] text-ink-3">采集成功率</div>
          <div className="font-mono-num mt-1 text-2xl font-bold text-accent-fg">
            {metrics ? `${metrics.source_success_rate_pct}%` : "--"}
          </div>
        </div>
        <div className="rounded-xl border border-line bg-surface p-3.5 shadow-card">
          <div className="text-[11px] text-ink-3">平均抓取耗时</div>
          <div className="font-mono-num mt-1 text-2xl font-bold text-ink">
            {metrics ? `${Math.round(metrics.avg_fetch_duration_ms)}ms` : "--"}
          </div>
        </div>
      </div>

      {/* Connector & Per-Source Health Panel */}
      {(metrics?.connectors?.x_fxtwitter || (metrics?.sources_health && metrics.sources_health.length > 0)) && (
        <section className="rounded-xl border border-line bg-surface p-4 shadow-card space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-ink-3">
              连接器与信源健康面板
            </h2>
            {metrics.connectors?.x_fxtwitter && (
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <span className="font-medium text-ink">X 免费连接器 (fxtwitter):</span>
                <span
                  className={`rounded-md px-2 py-0.5 font-semibold ${
                    metrics.connectors.x_fxtwitter.status === "healthy"
                      ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                      : metrics.connectors.x_fxtwitter.status === "degraded"
                        ? "bg-rose-500/15 text-rose-700 dark:text-rose-300"
                        : "bg-subtle text-ink-2"
                  }`}
                >
                  {metrics.connectors.x_fxtwitter.status}
                </span>
                <span className="font-mono-num text-ink-3">
                  最近轮询 {metrics.connectors.x_fxtwitter.last_polled} 账号 · 新增 {metrics.connectors.x_fxtwitter.last_new_posts} · 失败 {metrics.connectors.x_fxtwitter.last_failed}
                  {metrics.connectors.x_fxtwitter.backed_off_handles > 0
                    ? ` · 退避 ${metrics.connectors.x_fxtwitter.backed_off_handles}`
                    : ""}
                </span>
              </div>
            )}
          </div>

          {metrics.sources_health && metrics.sources_health.length > 0 && (() => {
            const enabledHealth = metrics.sources_health.filter((s) => s.enabled);
            const shownHealth = showAllHealth ? enabledHealth : enabledHealth.slice(0, 8);
            return (
              <div className="space-y-2">
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2 lg:grid-cols-4">
                  {shownHealth.map((sh) => (
                    <div
                      key={sh.source_id}
                      className="flex flex-col justify-between rounded-lg border border-line bg-subtle/50 p-2.5 text-xs"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="truncate font-medium text-ink" title={sh.name}>
                          {sh.name}
                        </span>
                        <span
                          className={`shrink-0 rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                            sh.health_status === "failing"
                              ? "bg-rose-500/15 text-rose-700 dark:text-rose-300"
                              : sh.health_status === "warning"
                                ? "bg-amber-500/15 text-amber-700 dark:text-amber-300"
                                : sh.health_status === "pending"
                                  ? "bg-subtle text-ink-3"
                                  : "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                          }`}
                        >
                          {sh.health_status === "failing"
                            ? sh.consecutive_failures > 0
                              ? `连续失败 ${sh.consecutive_failures}`
                              : "失败率偏高"
                            : sh.health_status === "warning"
                              ? sh.consecutive_failures > 0
                                ? `波动 (${sh.consecutive_failures})`
                                : "波动"
                              : sh.health_status === "pending"
                                ? "待首抓"
                                : "正常"}
                        </span>
                      </div>
                      <div className="font-mono-num mt-1.5 flex items-center justify-between text-[11px] text-ink-3">
                        <span>成功率 {sh.success_rate_pct !== null ? `${sh.success_rate_pct}%` : "--"}</span>
                        <span>{sh.sampled_runs > 0 ? `${Math.round(sh.avg_duration_ms)}ms` : "--"}</span>
                        <span>+{sh.recent_new_items} 条</span>
                      </div>
                    </div>
                  ))}
                </div>
                {enabledHealth.length > 8 && (
                  <button
                    type="button"
                    onClick={() => setShowAllHealth((v) => !v)}
                    className="text-xs font-medium text-accent-fg hover:underline"
                  >
                    {showAllHealth ? "收起健康列表" : `展开全部 ${enabledHealth.length} 个已启用信源健康指标`}
                  </button>
                )}
              </div>
            );
          })()}
        </section>
      )}

      {message && (
        <div
          className={`rounded-xl border px-4 py-2.5 text-xs ${
            messageTone === "error"
              ? "border-rose-300/80 bg-rose-50 text-rose-900 dark:border-rose-500/35 dark:bg-rose-500/10 dark:text-rose-200"
              : "border-sky-300/70 bg-sky-50 text-sky-900 dark:border-cyan-500/30 dark:bg-cyan-500/10 dark:text-cyan-200"
          }`}
        >
          {message}
        </div>
      )}

      {!PUBLIC_SITE && showAdd && (
        <form
          onSubmit={handleCreate}
          className="grid grid-cols-1 gap-3 rounded-2xl border border-line-strong bg-surface p-4 shadow-card sm:grid-cols-3"
        >
          <input
            required
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="名称（如 Mistral AI Blog）"
            className="rounded-xl border border-line bg-subtle px-3 py-2 text-xs text-ink"
          />
          <input
            required
            value={slug}
            onChange={(e) => setSlug(e.target.value)}
            placeholder="唯一标识（如 mistral-blog）"
            className="rounded-xl border border-line bg-subtle px-3 py-2 text-xs text-ink"
          />
          <select
            value={sourceType}
            onChange={(e) => setSourceType(e.target.value)}
            className="rounded-xl border border-line bg-subtle px-3 py-2 text-xs text-ink"
          >
            <option value="rss">RSS / Atom（兼容 RSSHub）</option>
            <option value="github_release">GitHub Releases API</option>
            <option value="webpage">官网新闻页 / XML Sitemap</option>
            <option value="lobsters">Lobste.rs JSON</option>
            <option value="devto">Dev.to API</option>
            <option value="github_trending">GitHub Trending</option>
            <option value="huggingface_models">Hugging Face Models</option>
            <option value="arxiv">arXiv API</option>
            <option value="bluesky">Bluesky 公开 API</option>
            <option value="mastodon">Mastodon 实例 API</option>
            <option value="reddit">Reddit JSON / RSS</option>
            <option value="v2ex">V2EX API</option>
            <option value="juejin">掘金热榜 API</option>
            <option value="youtube">YouTube 频道 RSS</option>
            <option value="podcast">播客 RSS</option>
          </select>
          <input
            required
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            placeholder="Feed 或 API 地址（https://...）"
            className="rounded-xl border border-line bg-subtle px-3 py-2 text-xs text-ink sm:col-span-2"
          />
          <div className="flex gap-2">
            <select
              value={contentKind}
              onChange={(e) => setContentKind(e.target.value)}
              className="flex-1 rounded-xl border border-line bg-subtle px-2 py-2 text-xs text-ink"
            >
              <option value="news">新闻/公告</option>
              <option value="discourse">观点/讨论帖</option>
            </select>
            <select
              value={groupName}
              onChange={(e) => setGroupName(e.target.value)}
              className="flex-1 rounded-xl border border-line bg-subtle px-2 py-2 text-xs text-ink"
            >
              <option value="official">大厂官方</option>
              <option value="community">社区观点</option>
              <option value="opensource">开源生态</option>
              <option value="media">科技媒体</option>
              <option value="research">学术论文</option>
            </select>
            <select
              value={credTier}
              onChange={(e) => setCredTier(e.target.value)}
              className="flex-1 rounded-xl border border-line bg-subtle px-2 py-2 text-xs text-ink"
            >
              <option value="official">官方</option>
              <option value="code">代码实锤</option>
              <option value="media">媒体</option>
              <option value="community">社区</option>
              <option value="paper">论文</option>
            </select>
          </div>
          <div className="flex justify-end gap-2 sm:col-span-3">
            <button
              type="button"
              onClick={() => setShowAdd(false)}
              className="rounded-xl border border-line px-3 py-1.5 text-xs text-ink-2"
            >
              取消
            </button>
            <button
              type="submit"
              className="rounded-xl bg-sky-600 px-4 py-1.5 text-xs font-semibold text-white dark:bg-sky-400 dark:text-slate-950"
            >
              保存信源
            </button>
          </div>
        </form>
      )}

      {/* Group filter tabs */}
      <div className="flex flex-wrap gap-1.5">
        {Object.entries(GROUP_LABELS).map(([key, label]) => (
          <button
            key={key}
            type="button"
            onClick={() => setGroupFilter(key)}
            className={`rounded-lg px-3 py-1.5 text-xs font-medium transition ${
              groupFilter === key
                ? "bg-accent-soft text-accent-fg ring-1 ring-sky-500/25"
                : "text-ink-2 hover:bg-subtle hover:text-ink"
            }`}
          >
            {label}
          </button>
        ))}
      </div>

      {/* Sources table */}
      <div className="overflow-x-auto rounded-2xl border border-line bg-surface shadow-card">
        <table className="w-full text-left text-xs">
          <thead className="border-b border-line bg-subtle/70 text-[11px] uppercase text-ink-3">
            <tr>
              <th className="px-4 py-3">信源</th>
              <th className="px-3 py-3">轨道 / 类型</th>
              <th className="px-3 py-3">状态</th>
              <th className="px-3 py-3">频率</th>
              <th className="px-3 py-3">累计入库</th>
              <th className="px-3 py-3">最近成功</th>
              {!PUBLIC_SITE && <th className="px-4 py-3 text-right">操作</th>}
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {visible.map((s) => (
              <tr key={s.id} className="hover:bg-surface-hover">
                <td className="px-4 py-3">
                  <div className="font-semibold text-ink">{s.name}</div>
                  {!PUBLIC_SITE && <div className="max-w-xs truncate text-[11px] text-ink-3">{s.url}</div>}
                  {!PUBLIC_SITE && s.last_error && (
                    <div className="mt-1 max-w-sm truncate text-[11px] text-rose-600 dark:text-rose-400" title={s.last_error}>
                      错误：{s.last_error}
                    </div>
                  )}
                </td>
                <td className="px-3 py-3">
                  <span
                    className={`mr-1.5 rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                      s.content_kind === "discourse"
                        ? "bg-amber-100 text-amber-800 dark:bg-amber-500/20 dark:text-amber-300"
                        : "bg-subtle text-ink-2"
                    }`}
                  >
                    {s.content_kind === "discourse" ? "观点" : "新闻"}
                  </span>
                  <span className="font-mono text-[11px] text-ink-3">{s.source_type}</span>
                </td>
                <td className="px-3 py-3">
                  {(() => {
                    const hStatus = healthBySourceId.get(s.id)?.health_status;
                    if (!s.enabled || hStatus === "disabled") {
                      return <span className="text-ink-3">已停用</span>;
                    }
                    if (hStatus === "failing" || s.consecutive_failures >= 3) {
                      return (
                        <span className="inline-flex items-center gap-1 text-rose-600 dark:text-rose-400">
                          <AlertCircle className="h-3.5 w-3.5" />
                          {s.consecutive_failures > 0 ? `失败 (${s.consecutive_failures})` : "失败率偏高"}
                        </span>
                      );
                    }
                    if (hStatus === "warning" || s.consecutive_failures > 0) {
                      return (
                        <span className="inline-flex items-center gap-1 text-amber-600 dark:text-amber-400">
                          <AlertCircle className="h-3.5 w-3.5" />
                          {s.consecutive_failures > 0 ? `波动 (${s.consecutive_failures})` : "波动"}
                        </span>
                      );
                    }
                    if (hStatus === "healthy" || s.last_success_at) {
                      return (
                        <span className="inline-flex items-center gap-1 text-emerald-600 dark:text-emerald-400">
                          <CheckCircle2 className="h-3.5 w-3.5" />
                          正常
                        </span>
                      );
                    }
                    return (
                      <span className="inline-flex items-center gap-1 text-ink-3">
                        <Clock className="h-3.5 w-3.5" />
                        待首抓
                      </span>
                    );
                  })()}
                </td>
                <td className="font-mono-num px-3 py-3 text-ink-2">{s.poll_interval_minutes}m</td>
                <td className="font-mono-num px-3 py-3 font-medium text-ink">{s.total_items}</td>
                <td className="font-mono-num px-3 py-3 text-ink-3">{formatRelativeTime(s.last_success_at)}</td>
                {!PUBLIC_SITE && (
                  <td className="px-4 py-3">
                    <div className="flex items-center justify-end gap-1.5">
                      <select
                        aria-label={`为 ${s.name} 绑定处理档案`}
                        disabled={busyId === s.id}
                        value={String(s.config_json?.profile || "news")}
                        onChange={(e) => void handleProfileChange(s, e.target.value)}
                        className="rounded-lg border border-line bg-subtle px-1.5 py-1 text-[11px] text-ink-2"
                      >
                        <option value="news">news</option>
                        <option value="creator">creator</option>
                        <option value="research">research</option>
                      </select>
                      <button
                        type="button"
                        disabled={busyId === s.id}
                        onClick={() => handleFetchOne(s)}
                        className="rounded-lg border border-line bg-subtle px-2 py-1 text-[11px] font-medium text-accent-fg hover:border-line-strong disabled:opacity-40"
                      >
                        测试抓取
                      </button>
                      <button
                        type="button"
                        disabled={busyId === s.id}
                        onClick={() => handleToggle(s)}
                        className="rounded-lg border border-line px-2 py-1 text-[11px] text-ink-2 hover:bg-subtle"
                      >
                        {s.enabled ? "停用" : "启用"}
                      </button>
                      <button
                        type="button"
                        disabled={busyId === s.id}
                        onClick={() => handleDelete(s)}
                        className="rounded-lg p-1 text-ink-3 hover:bg-rose-500/15 hover:text-rose-600 dark:hover:text-rose-400"
                        title="删除信源"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* Recent Fetch Runs Audit Log */}
      {metrics?.recent_runs?.length ? (
        <section className="rounded-2xl border border-line bg-surface p-4 shadow-card">
          <h2 className="mb-3 text-sm font-semibold text-ink">
            {PUBLIC_SITE ? "最近采集记录" : "最近采集运行审计日志（Top 25）"}
          </h2>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-line text-[11px] text-ink-3">
                <tr>
                  <th className="py-2 pr-3">信源</th>
                  <th className="py-2 pr-3">状态</th>
                  <th className="py-2 pr-3">拉取 / 新增</th>
                  <th className="py-2 pr-3">耗时</th>
                  <th className="py-2 pr-3">时间</th>
                  {!PUBLIC_SITE && <th className="py-2">错误信息</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-line">
                {metrics.recent_runs.map((r) => (
                  <tr key={r.id}>
                    <td className="py-2 pr-3 font-medium text-ink">{r.source_name}</td>
                    <td className="py-2 pr-3 font-mono text-[11px]">
                      <span
                        className={
                          r.status === "error"
                            ? "text-rose-600 dark:text-rose-400"
                            : r.status === "not_modified"
                            ? "text-ink-3"
                            : "text-emerald-600 dark:text-emerald-400"
                        }
                      >
                        {r.status}
                      </span>
                    </td>
                    <td className="font-mono-num py-2 pr-3 text-ink-2">
                      {r.fetched_count} / +{r.new_items_count}
                    </td>
                    <td className="font-mono-num py-2 pr-3 text-ink-3">{r.duration_ms ?? 0}ms</td>
                    <td className="font-mono-num py-2 pr-3 text-ink-3">{formatRelativeTime(r.started_at)}</td>
                    {!PUBLIC_SITE && (
                      <td className="max-w-xs truncate py-2 text-[11px] text-rose-600 dark:text-rose-400">
                        {r.error_message || "-"}
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ) : null}
    </div>
  );
}
