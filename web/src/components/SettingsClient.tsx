"use client";

import { useState } from "react";
import { BookMarked, Check, Copy, PlugZap, Sparkles } from "lucide-react";
import { apiFetch } from "@/lib/api";
import type { AiSettings, GleanSettings } from "@/lib/types";

const PRESETS = [
  { id: "deepseek", label: "DeepSeek 官方", base_url: "https://api.deepseek.com", model: "deepseek-chat" },
  { id: "openai", label: "OpenAI", base_url: "https://api.openai.com/v1", model: "gpt-4o-mini" },
  { id: "ollama", label: "本地 Ollama (零费用)", base_url: "http://127.0.0.1:11434/v1", model: "qwen2.5:7b" },
  { id: "custom", label: "自定义 OpenAI 兼容", base_url: "", model: "" },
];

export function SettingsClient({
  initialAi,
  initialGlean,
}: {
  initialAi: AiSettings | null;
  initialGlean: GleanSettings | null;
}) {
  const [aiEnabled, setAiEnabled] = useState(initialAi?.enabled ?? false);
  const [preset, setPreset] = useState(initialAi?.provider_preset ?? "deepseek");
  const [baseUrl, setBaseUrl] = useState(initialAi?.base_url ?? "https://api.deepseek.com");
  const [model, setModel] = useState(initialAi?.model ?? "deepseek-chat");
  const [apiKey, setApiKey] = useState("");
  const [hasApiKey, setHasApiKey] = useState(initialAi?.has_api_key ?? false);
  const [apiKeyPreview, setApiKeyPreview] = useState(initialAi?.api_key_preview ?? "");
  const [autoAnalyze, setAutoAnalyze] = useState(initialAi?.auto_analyze_on_fetch ?? false);
  const [dailyLimit, setDailyLimit] = useState(initialAi?.daily_request_limit ?? 50);
  const [todayRequests, setTodayRequests] = useState(initialAi?.today_requests ?? 0);
  const [aiStatus, setAiStatus] = useState<string | null>(null);
  const [aiBusy, setAiBusy] = useState(false);

  const [gleanEnabled, setGleanEnabled] = useState(initialGlean?.enabled ?? false);
  const [gleanUrl, setGleanUrl] = useState(initialGlean?.base_url ?? "http://127.0.0.1:3001");
  const [gleanToken, setGleanToken] = useState("");
  const [hasGleanToken, setHasGleanToken] = useState(initialGlean?.has_write_token ?? false);
  const [gleanTokenPreview, setGleanTokenPreview] = useState(initialGlean?.token_preview ?? "");
  const [gleanStatus, setGleanStatus] = useState<string | null>(null);
  const [gleanBusy, setGleanBusy] = useState(false);
  const [copiedSnippet, setCopiedSnippet] = useState(false);

  const mcpSnippet = JSON.stringify(
    [
      {
        name: "AI HOT 行业情报与观点",
        url: initialGlean?.mcp_server_url_hint || "http://127.0.0.1:8000/mcp",
        tools: [
          "get_today_brief",
          "search_events",
          "get_event_detail",
          "get_entity_timeline",
          "get_community_discourse",
          "list_sources_health",
        ],
        allowPrivate: true,
      },
    ],
    null,
    2
  );

  function selectPreset(id: string) {
    setPreset(id);
    const p = PRESETS.find((x) => x.id === id);
    if (p && p.base_url) {
      setBaseUrl(p.base_url);
      setModel(p.model);
    }
  }

  async function saveAi(clearKey = false, enabledOverride?: boolean) {
    setAiBusy(true);
    setAiStatus(null);
    // If user just entered a new API key and clicked Save, automatically enable AI unless explicitly overridden
    const nextEnabled =
      enabledOverride !== undefined
        ? enabledOverride
        : clearKey
        ? false
        : apiKey.trim()
        ? true
        : aiEnabled;
    try {
      const res = await apiFetch("/api/settings/ai", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          enabled: nextEnabled,
          provider_preset: preset,
          base_url: baseUrl,
          model,
          api_key: apiKey || undefined,
          clear_api_key: clearKey,
          auto_analyze_on_fetch: autoAnalyze,
          daily_request_limit: dailyLimit,
        }),
      });
      const data: AiSettings = await res.json();
      setAiEnabled(data.enabled);
      setHasApiKey(data.has_api_key);
      setApiKeyPreview(data.api_key_preview);
      setDailyLimit(data.daily_request_limit);
      setTodayRequests(data.today_requests);
      setApiKey("");
      setAiStatus(
        clearKey
          ? "已清除保存的 API Key 并切换为零费用模式。"
          : data.enabled && (data.has_api_key || data.provider_preset === "ollama")
          ? `AI Provider 配置已保存并立即生效（${data.model} 已启用）。`
          : data.enabled
          ? "已开启 AI 开关，请填入有效的 API Key 后保存生效。"
          : "配置已保存（当前 AI 总开关为关闭状态，开启右上角开关即可使用）。"
      );
    } finally {
      setAiBusy(false);
    }
  }

  async function testAi() {
    setAiBusy(true);
    setAiStatus("正在发送测试请求...");
    try {
      const res = await apiFetch("/api/settings/ai/test", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          enabled: true,
          provider_preset: preset,
          base_url: baseUrl,
          model,
          api_key: apiKey || undefined,
        }),
      });
      const data = await res.json();
      if (data.ok) {
        setAiStatus(`连接成功！响应：${data.reply}（Endpoint: ${data.endpoint}）`);
      } else {
        setAiStatus(`连接失败：${data.error}`);
      }
    } finally {
      setAiBusy(false);
    }
  }

  async function analyzePending() {
    setAiBusy(true);
    setAiStatus("正在对重要度最高且未解读的 5 起事件执行多视角 AI 分析...");
    try {
      const res = await apiFetch("/api/settings/ai/analyze-pending?limit=5", { method: "POST" });
      const data = await res.json();
      if (data.skipped_reason) {
        setAiStatus(`已跳过：${data.skipped_reason}`);
      } else {
        setAiStatus(`批量分析完成：成功 ${data.analyzed} 起，错误 ${data.errors?.length || 0} 起。`);
      }
    } finally {
      setAiBusy(false);
    }
  }

  async function saveGlean(clearToken = false) {
    setGleanBusy(true);
    setGleanStatus(null);
    try {
      const res = await apiFetch("/api/settings/glean", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          enabled: gleanEnabled,
          base_url: gleanUrl,
          write_token: gleanToken || undefined,
          clear_write_token: clearToken,
        }),
      });
      const data: GleanSettings = await res.json();
      setHasGleanToken(data.has_write_token);
      setGleanTokenPreview(data.token_preview);
      setGleanToken("");
      setGleanStatus("知拾归档配置已保存。");
    } finally {
      setGleanBusy(false);
    }
  }

  async function testGlean() {
    setGleanBusy(true);
    setGleanStatus("正在握手知拾 /api/mcp/write ...");
    try {
      const res = await apiFetch("/api/settings/glean/test", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          enabled: true,
          base_url: gleanUrl,
          write_token: gleanToken || undefined,
        }),
      });
      const data = await res.json();
      if (data.ok) {
        setGleanStatus(`知拾连接成功！已发现写入工具：${(data.tools || []).join(", ")}`);
      } else {
        setGleanStatus(`知拾连接失败：${data.error}`);
      }
    } finally {
      setGleanBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl font-bold text-ink">AI Provider 与知拾 (files-glean) 联动中心</h1>
        <p className="mt-1 text-xs text-ink-2">
          零 API Key 可完整运行采集、观点广场、多周期简报与只读 MCP；填入 DeepSeek Key 即刻启用多视角核查与中文解读。
        </p>
      </div>

      {/* Section 1: Pluggable AI Provider */}
      <section className="rounded-2xl border border-line bg-surface p-5 shadow-card sm:p-6">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2.5">
            <h2 className="flex items-center gap-2 text-base font-semibold text-ink">
              <Sparkles className="h-4 w-4 text-accent" />
              可插拔 AI 多视角分析引擎（BYOK）
            </h2>
            <span
              className={`rounded-full border px-2 py-0.5 text-[10px] font-bold ${
                aiEnabled && (hasApiKey || preset === "ollama")
                  ? "border-emerald-500/35 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                  : "border-line bg-subtle text-ink-3"
              }`}
            >
              {aiEnabled && (hasApiKey || preset === "ollama") ? "已启用生效" : "未启用"}
            </span>
          </div>
          <label className="inline-flex cursor-pointer items-center gap-2 text-xs font-medium text-ink">
            <input
              type="checkbox"
              checked={aiEnabled}
              disabled={aiBusy}
              onChange={(e) => {
                const checked = e.target.checked;
                setAiEnabled(checked);
                void saveAi(false, checked);
              }}
              className="h-4 w-4 accent-orange-600"
            />
            启用 AI 翻译、四维影响与反方视角核查（切换即保存）
          </label>
        </div>

        <div className="mt-4 flex flex-wrap gap-2">
          {PRESETS.map((p) => (
            <button
              key={p.id}
              type="button"
              onClick={() => selectPreset(p.id)}
              className={`rounded-xl border px-3 py-1.5 text-xs font-medium transition ${
                preset === p.id
                  ? "border-violet-400 bg-violet-50 text-violet-700 dark:border-violet-500/50 dark:bg-violet-500/15 dark:text-violet-200"
                  : "border-line bg-subtle text-ink-2 hover:text-ink"
              }`}
            >
              {p.label}
            </button>
          ))}
        </div>

        <div className="mt-4 grid grid-cols-1 gap-4 sm:grid-cols-3">
          <div>
            <label className="block text-[11px] font-medium text-ink-3">API Base URL</label>
            <input
              type="text"
              value={baseUrl}
              onChange={(e) => setBaseUrl(e.target.value)}
              placeholder="https://api.deepseek.com"
              className="mt-1 w-full rounded-xl border border-line bg-subtle px-3 py-2 text-xs text-ink focus:border-accent focus:bg-surface focus:outline-none"
            />
          </div>
          <div>
            <label className="block text-[11px] font-medium text-ink-3">模型名称</label>
            <input
              type="text"
              value={model}
              onChange={(e) => setModel(e.target.value)}
              placeholder="deepseek-chat"
              className="mt-1 w-full rounded-xl border border-line bg-subtle px-3 py-2 text-xs text-ink focus:border-accent focus:bg-surface focus:outline-none"
            />
          </div>
          <div>
            <label className="block text-[11px] font-medium text-ink-3">
              API Key {hasApiKey ? `（已加密保存：${apiKeyPreview}）` : "（留空则仅运行零费用模式）"}
            </label>
            <input
              type="password"
              value={apiKey}
              onChange={(e) => setApiKey(e.target.value)}
              placeholder={hasApiKey ? "留空保持现有密钥不变" : "sk-..."}
              className="mt-1 w-full rounded-xl border border-line bg-subtle px-3 py-2 text-xs text-ink focus:border-accent focus:bg-surface focus:outline-none"
            />
          </div>
        </div>

        <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border border-line bg-subtle/70 px-3.5 py-2.5 text-xs">
          <label className="inline-flex cursor-pointer items-center gap-2 text-ink-2">
            <input
              type="checkbox"
              checked={autoAnalyze}
              onChange={(e) => setAutoAnalyze(e.target.checked)}
              className="accent-violet-500"
            />
            采集入库后自动解读高优事件（默认关闭，严控费用）
          </label>

          <div className="flex flex-wrap items-center gap-3">
            <label className="inline-flex items-center gap-1.5 text-ink-2">
              <span>每日请求上限</span>
              <input
                type="number"
                min={1}
                max={1000}
                value={dailyLimit}
                onChange={(e) => setDailyLimit(Math.max(1, Number(e.target.value) || 1))}
                className="font-mono-num w-20 rounded-lg border border-line bg-surface px-2 py-1 text-xs text-ink"
              />
            </label>
            <span className="font-mono-num text-[11px] text-ink-3">
              今日已用 <strong className="text-violet-600 dark:text-violet-300">{todayRequests}</strong>/{dailyLimit}
            </span>
            <span className="rounded-md border border-emerald-300 bg-emerald-50 px-2 py-0.5 text-[10px] font-medium text-emerald-700 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-300">
              Paid Fallback: 已禁用
            </span>
          </div>
        </div>

        {aiStatus && (
          <div className="mt-3 rounded-xl border border-violet-300 bg-violet-50 px-3.5 py-2 text-xs text-violet-800 dark:border-violet-500/30 dark:bg-violet-500/10 dark:text-violet-200">
            {aiStatus}
          </div>
        )}

        <div className="mt-4 flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            disabled={aiBusy}
            onClick={() => saveAi(false)}
            className="rounded-xl bg-violet-600 px-4 py-2 text-xs font-semibold text-white hover:bg-violet-500 disabled:opacity-50"
          >
            保存 AI 配置
          </button>
          <button
            type="button"
            disabled={aiBusy}
            onClick={testAi}
            className="rounded-xl border border-line bg-subtle px-3.5 py-2 text-xs font-medium text-ink hover:border-line-strong"
          >
            测试模型连通性
          </button>
          <button
            type="button"
            disabled={aiBusy}
            onClick={analyzePending}
            className="rounded-xl border border-violet-300 bg-violet-50 px-3.5 py-2 text-xs font-medium text-violet-700 hover:bg-violet-100 dark:border-violet-500/35 dark:bg-violet-500/10 dark:text-violet-200"
          >
            批量分析 Top 5 未解读事件
          </button>
          {hasApiKey && (
            <button
              type="button"
              disabled={aiBusy}
              onClick={() => saveAi(true)}
              className="rounded-xl border border-rose-300 px-3 py-2 text-xs text-rose-600 hover:bg-rose-50 dark:border-rose-500/30 dark:text-rose-300 dark:hover:bg-rose-500/10"
            >
              清除已存密钥
            </button>
          )}
        </div>
      </section>

      {/* Section 2: Bidirectional files-glean MCP Integration */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <section className="rounded-2xl border border-line bg-surface p-5 shadow-card">
          <div className="flex items-center justify-between gap-2">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-accent-fg">
              <PlugZap className="h-4 w-4" />
              方向 1：在知拾 AI 对话中实时查询新闻与观点
            </h2>
            <button
              type="button"
              onClick={async () => {
                await navigator.clipboard.writeText(mcpSnippet);
                setCopiedSnippet(true);
                setTimeout(() => setCopiedSnippet(false), 1800);
              }}
              className="inline-flex items-center gap-1 rounded-lg border border-line bg-subtle px-2 py-1 text-[11px] text-ink hover:border-line-strong"
            >
              {copiedSnippet ? <Check className="h-3 w-3 text-emerald-500" /> : <Copy className="h-3 w-3" />}
              {copiedSnippet ? "已复制" : "复制白名单"}
            </button>
          </div>
          <p className="mt-2 text-xs leading-relaxed text-ink-2">
            本引擎已内置 6 个严格兼容知拾 <code className="rounded bg-subtle px-1 py-0.5 text-ink">mcp-client.ts</code> 的只读工具（含最新 <code className="rounded bg-subtle px-1 py-0.5 text-ink">get_community_discourse</code> 观点热评工具）。加入知拾 <code className="text-accent-fg">MCP_ALLOWED_SERVERS</code> 即可一键接入。
          </p>
          <pre className="mt-3 overflow-auto rounded-xl border border-line bg-subtle p-3 font-mono text-[11px] text-ink">
            {mcpSnippet}
          </pre>
        </section>

        <section className="rounded-2xl border border-line bg-surface p-5 shadow-card">
          <div className="flex items-center justify-between">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-emerald-700 dark:text-emerald-300">
              <BookMarked className="h-4 w-4" />
              方向 2：一键归档简报/事件到知拾文档库
            </h2>
            <label className="inline-flex cursor-pointer items-center gap-1.5 text-xs text-ink-2">
              <input
                type="checkbox"
                checked={gleanEnabled}
                onChange={(e) => setGleanEnabled(e.target.checked)}
                className="accent-emerald-500"
              />
              启用归档
            </label>
          </div>
          <p className="mt-2 text-xs leading-relaxed text-ink-2">
            在知拾「设置 → MCP 工具 → 对外写入文件」生成写入令牌（<code className="rounded bg-subtle px-1 py-0.5 text-ink">fgmcp_...</code>），填入下方即可通过 <code className="rounded bg-subtle px-1 py-0.5 text-ink">/api/mcp/write</code> 幂等归档与更新文档。
          </p>

          <div className="mt-4 space-y-3">
            <div>
              <label className="block text-[11px] font-medium text-ink-3">知拾站点地址</label>
              <input
                type="text"
                value={gleanUrl}
                onChange={(e) => setGleanUrl(e.target.value)}
                placeholder="https://files.toolscc.cn 或 http://127.0.0.1:3001"
                className="mt-1 w-full rounded-xl border border-line bg-subtle px-3 py-2 text-xs text-ink focus:border-accent focus:bg-surface focus:outline-none"
              />
            </div>
            <div>
              <label className="block text-[11px] font-medium text-ink-3">
                知拾 MCP 写入令牌 {hasGleanToken ? `（已保存：${gleanTokenPreview}）` : ""}
              </label>
              <input
                type="password"
                value={gleanToken}
                onChange={(e) => setGleanToken(e.target.value)}
                placeholder={hasGleanToken ? "留空保持现有令牌不变" : "fgmcp_..."}
                className="mt-1 w-full rounded-xl border border-line bg-subtle px-3 py-2 text-xs text-ink focus:border-accent focus:bg-surface focus:outline-none"
              />
            </div>
          </div>

          {gleanStatus && (
            <div className="mt-3 rounded-xl border border-emerald-300 bg-emerald-50 px-3 py-2 text-xs text-emerald-800 dark:border-emerald-500/30 dark:bg-emerald-500/10 dark:text-emerald-200">
              {gleanStatus}
            </div>
          )}

          <div className="mt-4 flex flex-wrap gap-2">
            <button
              type="button"
              disabled={gleanBusy}
              onClick={() => saveGlean(false)}
              className="rounded-xl bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
            >
              保存知拾配置
            </button>
            <button
              type="button"
              disabled={gleanBusy}
              onClick={testGlean}
              className="rounded-xl border border-line bg-subtle px-3.5 py-2 text-xs font-medium text-ink hover:border-line-strong"
            >
              测试知拾握手
            </button>
            {hasGleanToken && (
              <button
                type="button"
                disabled={gleanBusy}
                onClick={() => saveGlean(true)}
                className="rounded-xl border border-rose-300 px-3 py-2 text-xs text-rose-600 hover:bg-rose-50 dark:border-rose-500/30 dark:text-rose-300 dark:hover:bg-rose-500/10"
              >
                清除令牌
              </button>
            )}
          </div>
        </section>
      </div>
    </div>
  );
}
