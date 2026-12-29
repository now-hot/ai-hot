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

const field = "mt-2 h-11 w-full min-w-0 rounded-xl border border-line-strong bg-surface px-3.5 text-sm text-ink placeholder:text-ink-3 transition-colors hover:border-accent focus:border-accent focus:outline-none focus:ring-4 focus:ring-accent-soft";
const primary = "h-11 rounded-xl bg-accent px-4 text-sm font-semibold text-white shadow-[0_5px_16px_rgba(37,99,235,0.2)] transition hover:brightness-105 disabled:opacity-50";
const secondary = "h-11 rounded-xl border border-line-strong bg-surface px-4 text-sm font-medium text-ink transition hover:border-accent hover:text-accent-fg disabled:opacity-50";
const clear = "h-11 rounded-xl px-3 text-sm text-rose-600 transition hover:bg-rose-50 disabled:opacity-50 dark:text-rose-300 dark:hover:bg-rose-500/10";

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
    const sanitizedLimit = Math.max(0, Math.min(1_000_000, Math.floor(Number(dailyLimit) || 0)));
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
          daily_request_limit: sanitizedLimit,
        }),
      });
      const payload = await res.json().catch(() => null);
      if (!res.ok) {
        const detail =
          typeof payload?.detail === "string"
            ? payload.detail
            : Array.isArray(payload?.detail)
            ? payload.detail.map((item: { msg?: string }) => item?.msg).filter(Boolean).join("；")
            : `保存失败（HTTP ${res.status}）`;
        setAiStatus(`保存失败：${detail}`);
        return;
      }
      const data = payload as AiSettings;
      setAiEnabled(data.enabled);
      setHasApiKey(data.has_api_key);
      setApiKeyPreview(data.api_key_preview);
      setDailyLimit(data.daily_request_limit);
      setTodayRequests(data.today_requests);
      setApiKey("");
      const limitLabel = data.daily_request_limit === 0 ? "不限制" : `${data.daily_request_limit.toLocaleString()} 次/日`;
      setAiStatus(
        clearKey
          ? "已清除保存的 API Key 并切换为零费用模式。"
          : data.enabled && (data.has_api_key || data.provider_preset === "ollama")
          ? `AI Provider 配置已保存并立即生效（${data.model} 已启用，每日限额：${limitLabel}）。`
          : data.enabled
          ? "已开启 AI 开关，请填入有效的 API Key 后保存生效。"
          : "配置已保存（当前 AI 总开关为关闭状态，开启右上角开关即可使用）。"
      );
    } catch {
      setAiStatus("保存失败：网络异常或服务暂不可用，请稍后重试。");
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
    <div className="page-panel mobile-sheet mx-auto max-w-5xl px-4 pb-8 pt-4 max-sm:-my-3 max-sm:border-t-0 sm:px-8 sm:pt-6">
      <header className="border-b border-line pb-6">
        <p className="mb-3 text-xs font-semibold text-accent-fg">平台设置</p>
        <h1 className="section-title">AI 与知拾</h1>
        <p className="mt-3 text-sm leading-6 text-ink-2">
          这里的配置由平台共用，与访客的个人 AI 设置相互独立。
        </p>
      </header>

      {/* Section 1: Pluggable AI Provider */}
      <section className="border-b border-line py-7">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2.5">
            <h2 className="flex items-center gap-2 text-lg font-semibold text-ink">
              <Sparkles className="h-4 w-4 text-accent" />
              平台模型
            </h2>
            <span
              className={`rounded-md border px-2 py-0.5 text-xs font-medium ${
                aiEnabled && (hasApiKey || preset === "ollama")
                  ? "border-emerald-500/35 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                  : "border-line bg-subtle text-ink-3"
              }`}
            >
              {aiEnabled && (hasApiKey || preset === "ollama") ? "已启用" : "未启用"}
            </span>
          </div>
          <label className="inline-flex cursor-pointer items-center gap-2 text-sm font-medium text-ink">
            <input
              type="checkbox"
              checked={aiEnabled}
              disabled={aiBusy}
              onChange={(e) => {
                const checked = e.target.checked;
                setAiEnabled(checked);
                void saveAi(false, checked);
              }}
              className="h-4 w-4 accent-accent"
            />
            启用翻译与事件分析（自动保存）
          </label>
        </div>

        <div className="mt-5 flex flex-wrap gap-2">
          {PRESETS.map((p) => (
            <button
              key={p.id}
              type="button"
              onClick={() => selectPreset(p.id)}
              aria-pressed={preset === p.id}
              className={`rounded-lg border px-3 py-2 text-[13px] font-medium transition ${
                preset === p.id
                  ? "border-accent bg-accent-soft text-accent-fg"
                  : "border-line bg-surface text-ink-2 hover:border-accent hover:text-accent-fg"
              }`}
            >
              {p.label}
            </button>
          ))}
        </div>

        <div className="mt-5 grid min-w-0 gap-5 sm:grid-cols-2">
          <div className="min-w-0">
            <label htmlFor="baseUrl" className="block text-sm font-medium text-ink-2">API Base URL</label>
            <input
              type="text"
              id="baseUrl"
              value={baseUrl}
              onChange={(e) => setBaseUrl(e.target.value)}
              placeholder="https://api.deepseek.com"
              className={field}
            />
          </div>
          <div className="min-w-0">
            <label htmlFor="model" className="block text-sm font-medium text-ink-2">模型名称</label>
            <input
              type="text"
              id="model"
              value={model}
              onChange={(e) => setModel(e.target.value)}
              placeholder="deepseek-chat"
              className={field}
            />
          </div>
          <div className="min-w-0 sm:col-span-2">
            <label htmlFor="apiKey" className="block text-sm font-medium text-ink-2">
              API Key {hasApiKey ? `（已加密保存：${apiKeyPreview}）` : "（留空则仅运行零费用模式）"}
            </label>
            <input
              type="password"
              id="apiKey"
              value={apiKey}
              onChange={(e) => setApiKey(e.target.value)}
              placeholder={hasApiKey ? "留空保持现有密钥不变" : "sk-..."}
              className={field}
            />
          </div>
        </div>

        <div className="mt-5 flex flex-wrap items-center justify-between gap-4 text-[13px]">
          <label className="inline-flex cursor-pointer items-center gap-2 text-ink-2">
            <input
              type="checkbox"
              checked={autoAnalyze}
              onChange={(e) => setAutoAnalyze(e.target.checked)}
              className="h-4 w-4 accent-accent"
            />
            采集后自动解读高优先级事件
          </label>

          <div className="flex flex-wrap items-center gap-2.5">
            <label className="inline-flex items-center gap-1.5 text-ink-2">
              <span>每日请求上限</span>
              <input
                type="number"
                min={0}
                max={1000000}
                value={dailyLimit}
                onChange={(e) => {
                  const raw = e.target.value.trim();
                  if (raw === "") {
                    setDailyLimit(0);
                    return;
                  }
                  const n = Number(raw);
                  if (!Number.isNaN(n)) {
                    setDailyLimit(Math.max(0, Math.min(1_000_000, Math.floor(n))));
                  }
                }}
                className="font-mono-num w-28 rounded-lg border border-line bg-surface px-2.5 py-1 text-xs text-ink"
              />
            </label>
            <button
              type="button"
              onClick={() => setDailyLimit(0)}
              className={`rounded-lg border px-2 py-1 text-xs font-medium transition ${
                dailyLimit === 0
                  ? "border-accent bg-accent-soft text-accent-fg"
                  : "border-line bg-surface text-ink-2 hover:border-accent hover:text-accent-fg"
              }`}
            >
              不限制 (0)
            </button>
            <span className="text-[13px] tabular-nums text-ink-2">
              今日已用 <strong className="text-accent-fg">{todayRequests}</strong> /{" "}
              {dailyLimit === 0 ? "不限制" : dailyLimit.toLocaleString()}
            </span>
          </div>
        </div>
        <p className="mt-2 text-xs text-ink-3">
          设为 0 表示不限制（单日最高可填 1,000,000）。设置正数上限时，后台自动解读最多占用 50%，其余自动预留给发帖工坊与手动生成。
        </p>

        {aiStatus && (
          <div role="status" className="mt-4 break-words rounded-lg bg-subtle px-4 py-3 text-sm text-ink-2">
            {aiStatus}
          </div>
        )}

        <div className="mt-6 flex flex-wrap items-center gap-2.5">
          <button
            type="button"
            disabled={aiBusy}
            onClick={() => saveAi(false)}
            className={primary}
          >
            保存 AI 配置
          </button>
          <button
            type="button"
            disabled={aiBusy}
            onClick={testAi}
            className={secondary}
          >
            测试连接
          </button>
          <button
            type="button"
            disabled={aiBusy}
            onClick={analyzePending}
            className={secondary}
          >
            分析 5 条待处理事件
          </button>
          {hasApiKey && (
            <button
              type="button"
              disabled={aiBusy}
              onClick={() => saveAi(true)}
              className={clear}
            >
              清除已存密钥
            </button>
          )}
        </div>
      </section>

      {/* Section 2: Bidirectional files-glean MCP Integration */}
      <div className="grid min-w-0 divide-y divide-line lg:grid-cols-2 lg:divide-x lg:divide-y-0">
        <section className="min-w-0 py-7 lg:pr-8">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="flex items-center gap-2 text-lg font-semibold text-ink">
              <PlugZap className="h-4 w-4 text-accent-fg" />
              知拾实时查询
            </h2>
            <button
              type="button"
              onClick={async () => {
                await navigator.clipboard.writeText(mcpSnippet);
                setCopiedSnippet(true);
                setTimeout(() => setCopiedSnippet(false), 1800);
              }}
              className="inline-flex h-9 items-center gap-2 rounded-lg px-2 text-[13px] font-medium text-accent-fg hover:bg-accent-soft"
            >
              {copiedSnippet ? <Check className="h-3 w-3 text-emerald-500" /> : <Copy className="h-3 w-3" />}
              {copiedSnippet ? "已复制" : "复制白名单"}
            </button>
          </div>
          <p className="mt-3 break-words text-[13px] leading-6 text-ink-2">
            只读 MCP 工具 · <code className="text-ink">MCP_ALLOWED_SERVERS</code>
          </p>
          <pre className="mt-4 overflow-auto rounded-lg bg-subtle p-4 font-mono text-xs leading-5 text-ink">
            {mcpSnippet}
          </pre>
        </section>

        <section className="min-w-0 py-7 lg:pl-8">
          <div className="flex flex-wrap items-center justify-between">
            <h2 className="flex items-center gap-2 text-lg font-semibold text-ink">
              <BookMarked className="h-4 w-4 text-accent-fg" />
              归档至知拾
            </h2>
            <label className="inline-flex cursor-pointer items-center gap-1.5 text-xs text-ink-2">
              <input
                type="checkbox"
                checked={gleanEnabled}
                onChange={(e) => setGleanEnabled(e.target.checked)}
                className="h-4 w-4 accent-accent"
              />
              启用归档
            </label>
          </div>
          <p className="mt-3 break-words text-[13px] leading-6 text-ink-2">
            简报与事件归档 · <code className="text-ink">/api/mcp/write</code>
          </p>

          <div className="mt-4 space-y-5">
            <div className="min-w-0">
              <label htmlFor="gleanUrl" className="block text-sm font-medium text-ink-2">知拾站点地址</label>
              <input
                type="text"
                id="gleanUrl"
                value={gleanUrl}
                onChange={(e) => setGleanUrl(e.target.value)}
                placeholder="https://files.toolscc.cn 或 http://127.0.0.1:3001"
                className={field}
              />
            </div>
            <div className="min-w-0">
              <label htmlFor="gleanToken" className="block text-sm font-medium text-ink-2">
                知拾 MCP 写入令牌 {hasGleanToken ? `（已保存：${gleanTokenPreview}）` : ""}
              </label>
              <input
                type="password"
                id="gleanToken"
                value={gleanToken}
                onChange={(e) => setGleanToken(e.target.value)}
                placeholder={hasGleanToken ? "留空保持现有令牌不变" : "fgmcp_..."}
                className={field}
              />
            </div>
          </div>

          {gleanStatus && (
            <div role="status" className="mt-4 break-words rounded-lg bg-subtle px-4 py-3 text-sm text-ink-2">
              {gleanStatus}
            </div>
          )}

          <div className="mt-6 flex flex-wrap gap-2.5">
            <button
              type="button"
              disabled={gleanBusy}
              onClick={() => saveGlean(false)}
              className={primary}
            >
              保存知拾配置
            </button>
            <button
              type="button"
              disabled={gleanBusy}
              onClick={testGlean}
              className={secondary}
            >
              测试连接
            </button>
            {hasGleanToken && (
              <button
                type="button"
                disabled={gleanBusy}
                onClick={() => saveGlean(true)}
                className={clear}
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
