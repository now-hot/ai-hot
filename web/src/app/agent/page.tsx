"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import {
  ArrowUpRight,
  BookOpen,
  Check,
  CheckCircle2,
  Clock3,
  Code2,
  Copy,
  Download,
  FileText,
  Flame,
  LoaderCircle,
  RefreshCw,
  Rss,
  Search,
  Sparkles,
  Star,
  Terminal,
  Zap,
} from "lucide-react";
import { WritingPreview } from "@/components/WritingPreview";
import { CATEGORY_LABELS, PUBLIC_SITE } from "@/lib/api";

const base = "/api/v1/agent";

const VIEWS = [
  ["express", "X 圈动态", Zap],
  ["featured", "精选", Star],
  ["latest", "最新", Clock3],
  ["hot", "热点", Flame],
  ["search", "搜索", Search],
  ["brief", "简报", FileText],
  ["rss.xml", "RSS", Rss],
] as const;

type ViewKey = (typeof VIEWS)[number][0];
type ClientKey = "claude" | "cursor" | "codex" | "openclaw" | "mcp";
type SceneKey = "express_remix" | "topic_dive" | "creator_pick" | "research_brief";

const EXPRESS_ROLES = [
  ["all", "全部角色"],
  ["company", "AI 公司官方"],
  ["founder", "创始人"],
  ["researcher", "研究员"],
  ["developer", "开发者"],
  ["blogger", "博主"],
  ["investor", "投资人"],
  ["cn_creator", "中文创作者"],
] as const;

const EXPRESS_CATEGORIES = [
  ["", "全部分类"],
  ["new_model", "新模型"],
  ["product_launch", "产品发布"],
  ["research_eval", "研究评测"],
  ["tutorial", "实操教程"],
  ["opinion", "观点访谈"],
  ["compute_chip", "算力芯片"],
  ["funding", "创业投资"],
  ["business", "商业动态"],
  ["enterprise", "企业落地"],
  ["safety_policy", "安全监管"],
] as const;

const REMIX_TARGET_OPTIONS = [
  "X 串帖（4-5 条，--- 分隔）",
  "X 单帖（≤115 汉字 + 链接）",
  "微信公众号深度长文",
  "小红书分卡干货笔记",
  "60 秒短视频口播脚本",
] as const;

const field = "mt-1.5 h-10 w-full rounded-lg border border-line-strong bg-surface px-2.5 text-sm text-ink";
const action =
  "inline-flex h-9 items-center justify-center gap-1.5 rounded-lg px-3 text-[13px] font-semibold transition-colors";

function CopyButton({
  value,
  label,
  variant = "primary",
  className = "",
}: {
  value: string;
  label: string;
  variant?: "primary" | "secondary";
  className?: string;
}) {
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    if (!copied) return;
    const timer = window.setTimeout(() => setCopied(false), 1800);
    return () => window.clearTimeout(timer);
  }, [copied]);

  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
    } catch {
      window.prompt("请手动复制", value);
    }
  }

  const tone =
    variant === "primary"
      ? "bg-accent text-white hover:brightness-95"
      : "border border-line-strong bg-surface text-ink hover:bg-subtle";

  return (
    <button
      type="button"
      className={`${action} ${tone} disabled:opacity-50 ${className}`}
      onClick={copy}
      disabled={!value}
      aria-live="polite"
    >
      {copied ? <Check size={15} /> : <Copy size={15} />}
      <span className="grid">
        <span className={`col-start-1 row-start-1 ${copied ? "invisible" : ""}`}>{label}</span>
        {copied && <span className="col-start-1 row-start-1">已复制</span>}
      </span>
    </button>
  );
}

function Preview({
  url,
  rss,
  raw,
  expand,
}: {
  url: string;
  rss: boolean;
  raw: boolean;
  expand?: () => void;
}) {
  const [body, setBody] = useState("");
  const [items, setItems] = useState<{ title: string; link: string; description: string }[]>([]);
  const [error, setError] = useState("");
  useEffect(() => {
    if (!url) return;
    const controller = new AbortController();
    const timer = window.setTimeout(async () => {
      const timeout = window.setTimeout(() => controller.abort("timeout"), 15000);
      try {
        const response = await fetch(url, {
          signal: controller.signal,
          credentials: "omit",
          cache: "no-store",
          redirect: "error",
        });
        if (
          !response.ok ||
          !response.headers.get("content-type")?.startsWith(rss ? "application/rss+xml" : "text/markdown")
        ) {
          throw new Error();
        }
        const text = await response.text();
        if (!text.trim()) throw new Error();
        if (rss) {
          const channel = new DOMParser()
            .parseFromString(text, "application/xml")
            .querySelector("rss > channel");
          if (!channel) throw new Error();
          setItems(
            Array.from(channel.querySelectorAll("item"), (item) => ({
              title: item.querySelector("title")?.textContent || "",
              link: item.querySelector("link")?.textContent || "",
              description:
                new DOMParser().parseFromString(
                  item.querySelector("description")?.textContent || "",
                  "text/html"
                ).body.textContent || "",
            }))
          );
        }
        setBody(text);
        setError("");
      } catch {
        if (controller.signal.reason === "timeout") setError("请求超时，请重试");
        else if (!controller.signal.aborted) setError("暂时无法获取数据，请重试");
      } finally {
        window.clearTimeout(timeout);
      }
    }, 250);
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [url, rss]);

  if (error) return <p role="alert" className="text-sm text-ink-2">{error}</p>;
  if (!body) {
    return (
      <p role="status" className="flex items-center gap-2 text-sm text-ink-3">
        <LoaderCircle className="motion-safe:animate-spin" size={16} />
        正在读取实时数据…
      </p>
    );
  }
  if (raw) {
    return (
      <pre className="whitespace-pre-wrap text-[13px] leading-6 text-ink-2 [overflow-wrap:anywhere]">
        {body}
      </pre>
    );
  }
  const emptyResult = rss
    ? !items.length
    : body.trimEnd().endsWith("暂无符合条件的新闻事件。") ||
      body.trimEnd().endsWith("暂无符合条件的一手速递。");
  if (emptyResult) {
    return (
      <div role="status">
        {rss ? <p className="text-sm text-ink-3">暂无符合条件的新闻事件</p> : <WritingPreview content={body} />}
        {expand && (
          <button
            type="button"
            className="mt-4 inline-flex items-center gap-2 text-sm font-medium text-accent-fg hover:underline"
            onClick={expand}
          >
            <Clock3 size={16} />
            扩大到近 7 天查看
          </button>
        )}
      </div>
    );
  }
  if (!rss) return <WritingPreview content={body} />;
  return (
    <ol className="divide-y divide-line">
      {items.map(({ title, link, description }, index) => (
        <li key={index} className="py-4 first:pt-0">
          <h3 className="font-semibold">
            {/^https?:\/\//i.test(link) ? (
              <a href={link} target="_blank" rel="noreferrer" className="hover:text-accent-fg">
                {title}
              </a>
            ) : (
              title
            )}
          </h3>
          <p className="mt-1 text-sm leading-6 text-ink-2">{description}</p>
        </li>
      ))}
    </ol>
  );
}

export default function AgentPage() {
  const [origin, setOrigin] = useState("");
  const [clientTab, setClientTab] = useState<ClientKey>("claude");
  const [highlightScene, setHighlightScene] = useState<SceneKey | "">("");

  // Editable prompt card parameters
  const [sceneRemixRole, setSceneRemixRole] = useState<string>("all");
  const [sceneRemixTarget, setSceneRemixTarget] = useState<string>(REMIX_TARGET_OPTIONS[0]);
  const [sceneTopicKeyword, setSceneTopicKeyword] = useState<string>("Claude Code");
  const [sceneTopicWindow, setSceneTopicWindow] = useState<"24h" | "7d" | "30d">("7d");
  const [sceneCreatorWindow, setSceneCreatorWindow] = useState<"24h" | "7d">("24h");
  const [sceneCreatorLimit, setSceneCreatorLimit] = useState<string>("10");
  const [sceneResearchLang, setSceneResearchLang] = useState<"bi" | "zh" | "en">("bi");

  // Live Playground state
  const [view, setView] = useState<ViewKey>("express");
  const [period, setPeriod] = useState("edition");
  const [range, setRange] = useState<"24h" | "7d" | "30d">("24h");
  const [category, setCategory] = useState("");
  const [expressRole, setExpressRole] = useState("all");
  const [expressCategory, setExpressCategory] = useState("");
  const [expressViralOnly, setExpressViralOnly] = useState(true);
  const [expressSort, setExpressSort] = useState<"hot" | "latest">("hot");
  const [profile, setProfile] = useState<"news" | "creator" | "research">("creator");
  const [lang, setLang] = useState<"zh" | "en" | "bi">("zh");
  const [limit, setLimit] = useState("10");
  const [query, setQuery] = useState("");
  const [raw, setRaw] = useState(false);
  const [refresh, setRefresh] = useState(0);

  const playgroundRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    setOrigin(window.location.origin);
    const sp = new URLSearchParams(window.location.search);
    const scene = sp.get("scene");
    if (
      scene === "express_remix" ||
      scene === "topic_dive" ||
      scene === "creator_pick" ||
      scene === "research_brief"
    ) {
      setHighlightScene(scene);
      if (scene === "express_remix") {
        setView("express");
        setExpressViralOnly(true);
      } else if (scene === "topic_dive") {
        setView("search");
        setQuery("Claude Code");
      } else if (scene === "creator_pick") {
        setView("featured");
        setProfile("creator");
      } else if (scene === "research_brief") {
        setView("featured");
        setProfile("research");
        setLang("bi");
      }
    }
  }, []);

  const siteBase = origin || "https://aihot.toolscc.xyz";
  const agentBase = `${siteBase}${base}`;

  const installPrompt = `请从 ${agentBase}/skill.zip 下载 now-aihot Skill，检查包内 now-aihot/SKILL.md 确认站点为 ${siteBase} 后安装到当前客户端的 skills 目录。如有同名 Skill 请先询问我。安装完成后请先读取 ${agentBase} 校验接口，再查近 24 小时 X 圈动态爆款 Top 5，附互动数据和原帖链接。`;

  const clientGuides: Record<
    ClientKey,
    { label: string; badge: string; desc: string; code: string; copyLabel: string }
  > = {
    claude: {
      label: "Claude Code",
      badge: "推荐 · 免 Key",
      desc: "发给 Claude Code 一句话自动安装 Skill，或在终端用 npx 一键安装；完全免费匿名只读，无需 API Key 或卡密。",
      code: installPrompt,
      copyLabel: "复制 Claude Code 安装指令",
    },
    cursor: {
      label: "Cursor",
      badge: "Skill / 规则",
      desc: "把下面指令发给 Cursor Agent 自动安装 now-aihot Skill（或在项目 .cursor/rules 中引用接口地址）。",
      code: installPrompt,
      copyLabel: "复制 Cursor 安装指令",
    },
    codex: {
      label: "Codex CLI",
      badge: "命令行",
      desc: "在终端通过开源仓库直接安装 Skill，或将下方 Skill 下载指令直接发给 Codex。",
      code: `npx skills add now-hot/ai-hot --skill ai-hot -g`,
      copyLabel: "复制安装命令",
    },
    openclaw: {
      label: "OpenClaw / 其他 Agent",
      badge: "通用 HTTP",
      desc: "任何支持网页抓取 / HTTP GET 的 Agent（OpenClaw、Cherry Studio、Dify、Coze 等）直接读取以下入口文档即可发现全部接口：",
      code: `# 能力说明与参数表\n${agentBase}\n\n# 今日爆款 X 圈动态（适合直接二创）\n${agentBase}/express?window=24h&viral_only=true&sort=hot&limit=10\n\n# 创作者视角新闻精选（带选题钩子与争议焦点）\n${agentBase}/featured?profile=creator&window=24h&limit=10`,
      copyLabel: "复制全部核心地址",
    },
    mcp: {
      label: "自托管 MCP",
      badge: "9 个只读工具",
      desc: "公开站为了零门槛免鉴权仅开放匿名 HTTP + Skill；如你自建了 AI HOT 实例，可开启 Streamable HTTP MCP（含 9 个分阶段情报与速递工具）：",
      code: JSON.stringify(
        {
          mcpServers: {
            "ai-hot": {
              url: "http://127.0.0.1:8000/mcp",
              headers: {
                Authorization: "Bearer <你的_AIHOT_MCP_TOKEN>",
              },
            },
          },
        },
        null,
        2
      ),
      copyLabel: "复制 MCP 配置 JSON",
    },
  };

  // Parametric Scenario Prompts
  const sceneRemixUrl = useMemo(() => {
    const p = new URLSearchParams({
      window: "24h",
      viral_only: "true",
      sort: "hot",
      limit: "10",
    });
    if (sceneRemixRole !== "all") p.set("role", sceneRemixRole);
    return `${agentBase}/express?${p}`;
  }, [agentBase, sceneRemixRole]);

  const sceneRemixPrompt = useMemo(
    () =>
      `请读取 ${sceneRemixUrl} 获取最近 24 小时高互动 AI 一手爆款动态，挑出最值得传播的 1 条，按「反差/结果钩子 → 人话拆解核心变化 → 硬数据与原声证据 → 冷静边界与原帖链接」改写成【${sceneRemixTarget}】。禁用「震惊」「炸了」「王炸」等标题党词汇，严禁虚构亲身实测。`,
    [sceneRemixUrl, sceneRemixTarget]
  );

  const sceneTopicUrl = useMemo(() => {
    const kw = sceneTopicKeyword.trim() || "Claude Code";
    return `${agentBase}/search?q=${encodeURIComponent(kw)}&window=${sceneTopicWindow}&limit=10`;
  }, [agentBase, sceneTopicKeyword, sceneTopicWindow]);

  const sceneTopicPrompt = useMemo(() => {
    const kw = sceneTopicKeyword.trim() || "Claude Code";
    return `请读取 ${sceneTopicUrl} 检索最近 ${sceneTopicWindow} 关于「${kw}」的聚合事件，并进一步读取前 2 条结果的报道时间线（含近 30 天前情），按时间顺序整理一份事实核对简报，区分官方确认与社区观点并附原文链接。`;
  }, [sceneTopicUrl, sceneTopicKeyword, sceneTopicWindow]);

  const sceneCreatorUrl = useMemo(
    () => `${agentBase}/featured?profile=creator&window=${sceneCreatorWindow}&limit=${sceneCreatorLimit}`,
    [agentBase, sceneCreatorWindow, sceneCreatorLimit]
  );

  const sceneCreatorPrompt = useMemo(
    () =>
      `请读取 ${sceneCreatorUrl} 获取创作者视角 AI 新闻精选（含选题钩子、切入角度与争议焦点），帮我筛选 3 个今天最适合写成爆文的选题，每个给出 1 个克制有信息差的标题、核心数据依据和切入角度。`,
    [sceneCreatorUrl]
  );

  const sceneResearchUrl = useMemo(
    () => `${agentBase}/featured?profile=research&lang=${sceneResearchLang}&window=7d&limit=10`,
    [agentBase, sceneResearchLang]
  );

  const sceneResearchPrompt = useMemo(
    () =>
      `请读取 ${sceneResearchUrl} 获取研究工程视角 AI 进展，按「新模型 / 开源代码 / 评测基准 / 架构细节」分类汇总，保留关键指标、论文或仓库链接，并指出尚未验证的边界条件。`,
    [sceneResearchUrl]
  );

  const verifyPrompt = `请先读取 ${agentBase} 确认连接正常。然后调用 ${agentBase}/express?window=24h&viral_only=true&sort=hot&limit=5，列出今天最火的 5 条 AI 一手动态，每条附作者、互动数据、1 句话中文总结和原帖链接。`;
  const followUpPrompt = `从上面 5 条里挑出最有信息差的一条，不要照搬原话，按「结果钩子 + 人话拆解 + 硬数据 + 冷静边界」改写成一条 4 段式中文 X 串帖（各段用 --- 分隔），并附带 2 个微信公众号备选标题。`;

  // Live Playground URL computation
  const rss = view === "rss.xml";
  const brief = view === "brief";
  const isExpress = view === "express";
  const supportsProfile = view === "featured" || (brief && period !== "edition");
  const supportsLang = isExpress || view === "featured" || (brief && period !== "edition");

  const validLimit = Number.isInteger(Number(limit)) && Number(limit) >= 1 && Number(limit) <= 30;
  const playgroundUrl = useMemo(() => {
    if (!origin) return "";
    if (brief) {
      if (period === "edition") return `${origin}${base}/edition`;
      const p = new URLSearchParams({ profile, lang });
      return `${origin}${base}/${period}?${p}`;
    }
    if (!validLimit) return "";
    if (view === "search" && !query.trim()) return "";
    if (isExpress) {
      const p = new URLSearchParams({
        window: range,
        limit: String(Number(limit)),
        sort: expressSort,
        lang,
      });
      if (expressRole !== "all") p.set("role", expressRole);
      if (expressCategory) p.set("category", expressCategory);
      if (expressViralOnly) p.set("viral_only", "true");
      if (query.trim()) p.set("q", query.trim());
      return `${origin}${base}/express?${p}`;
    }
    const p = new URLSearchParams({ window: range, limit: String(Number(limit)) });
    if (category) p.set("category", category);
    if ((rss || view === "search") && query.trim()) p.set("q", query.trim());
    if (view === "featured") {
      p.set("profile", profile);
      p.set("lang", lang);
    }
    return `${origin}${base}/${view}?${p}`;
  }, [
    origin,
    brief,
    period,
    profile,
    lang,
    validLimit,
    view,
    query,
    isExpress,
    range,
    limit,
    expressSort,
    expressRole,
    expressCategory,
    expressViralOnly,
    category,
    rss,
  ]);

  function openInPlayground(preset: SceneKey) {
    setHighlightScene(preset);
    if (preset === "express_remix") {
      setView("express");
      setRange("24h");
      setExpressRole(sceneRemixRole);
      setExpressViralOnly(true);
      setExpressSort("hot");
      setLimit("10");
    } else if (preset === "topic_dive") {
      setView("search");
      setQuery(sceneTopicKeyword.trim() || "Claude Code");
      setRange(sceneTopicWindow);
      setLimit("10");
    } else if (preset === "creator_pick") {
      setView("featured");
      setProfile("creator");
      setRange(sceneCreatorWindow);
      setLimit(sceneCreatorLimit);
      setLang("zh");
    } else if (preset === "research_brief") {
      setView("featured");
      setProfile("research");
      setRange("7d");
      setLimit("10");
      setLang(sceneResearchLang);
    }
    playgroundRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  const activeClient = clientGuides[clientTab];

  return (
    <div className="space-y-6">
      {/* Hero + 3-Step Guided Onboarding */}
      <section className="page-panel mobile-sheet px-4 pb-6 pt-4 max-sm:-my-3 max-sm:border-t-0 sm:px-6 sm:pt-6 lg:px-8">
        <header className="flex flex-wrap items-start justify-between gap-4 border-b border-line pb-5">
          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="section-title">Agent 接入台</h1>
              <span className="rounded-full border border-emerald-600/30 bg-emerald-500/10 px-2.5 py-0.5 text-xs font-semibold text-emerald-700 dark:text-emerald-300">
                完全免费 · 免 API Key · 免卡密
              </span>
              <a
                href={base}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 text-[13px] text-accent-fg hover:underline"
              >
                Markdown 接口说明 <ArrowUpRight size={14} />
              </a>
            </div>
            <p className="max-w-3xl text-sm leading-relaxed text-ink-2">
              把全球 150+ X 圈 AI 一手账号实时动态、可信度分级新闻、近 30 天前情脉络与爆文二创工作流，3 步直接接入你的 Claude Code、Cursor、Codex 或 OpenClaw。
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            <a
              className={`${action} border border-line-strong bg-surface text-ink hover:bg-subtle`}
              href={`${base}/skill.zip`}
              download
            >
              <Download size={15} />
              下载 Skill (.zip)
            </a>
            <CopyButton label="一键复制安装提示词" value={installPrompt} />
          </div>
        </header>

        {/* Step 1: Client Tabs */}
        <div className="mt-6 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="flex items-center gap-2 text-sm font-bold text-ink">
              <span className="inline-flex h-5 w-5 items-center justify-center rounded-full bg-accent text-[11px] font-bold text-white">
                1
              </span>
              选择你的 AI 工具，复制接入配置
            </h2>
            <span className="text-xs text-ink-3">只读访问，不读取本地文件，不操作任何社交账号</span>
          </div>

          <div role="tablist" aria-label="AI 客户端类型" className="flex flex-wrap gap-1.5">
            {(Object.keys(clientGuides) as ClientKey[]).map((key) => {
              const g = clientGuides[key];
              const active = clientTab === key;
              return (
                <button
                  key={key}
                  type="button"
                  role="tab"
                  aria-selected={active}
                  onClick={() => setClientTab(key)}
                  className={`inline-flex h-9 items-center gap-1.5 rounded-lg border px-3 text-xs font-semibold transition ${
                    active
                      ? "border-accent bg-accent-soft text-accent-fg"
                      : "border-line bg-surface text-ink-2 hover:border-line-strong hover:text-ink"
                  }`}
                >
                  <Terminal size={13} />
                  {g.label}
                </button>
              );
            })}
          </div>

          <div className="rounded-xl border border-line bg-subtle/50 p-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-xs leading-relaxed text-ink-2">{activeClient.desc}</p>
              <span className="rounded-md bg-surface px-2 py-0.5 text-[11px] font-medium text-ink-3 border border-line">
                {activeClient.badge}
              </span>
            </div>
            <pre className="mt-3 overflow-x-auto whitespace-pre-wrap rounded-lg border border-line bg-surface p-3 font-mono text-xs leading-6 text-ink [overflow-wrap:anywhere]">
              {activeClient.code}
            </pre>
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <CopyButton value={activeClient.code} label={activeClient.copyLabel} />
              {clientTab === "mcp" && (
                <span className="text-xs text-ink-3">
                  {PUBLIC_SITE
                    ? "当前为公开站：直接使用上面 Claude / Cursor / 通用 HTTP 即可免 Key 接入。"
                    : "本地或自建实例可通过环境变量 AIHOT_MCP_TOKEN 控制访问令牌。"}
                </span>
              )}
            </div>
          </div>
        </div>

        {/* Step 2: 4 Editable Parametric Prompt Cards */}
        <div className="mt-8 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="flex items-center gap-2 text-sm font-bold text-ink">
              <span className="inline-flex h-5 w-5 items-center justify-center rounded-full bg-accent text-[11px] font-bold text-white">
                2
              </span>
              拿走即用的 4 个核心场景（可直接改参数并复制提示词）
            </h2>
            <span className="text-xs text-ink-3">点「预览真数据」可直接在下方调试台核验返回结果</span>
          </div>

          <div className="grid gap-4 md:grid-cols-2">
            {/* Card 1: Viral Express Remix */}
            <article
              className={`flex flex-col justify-between rounded-xl border p-4 transition ${
                highlightScene === "express_remix"
                  ? "border-accent bg-accent-soft/20 shadow-sm"
                  : "border-line bg-surface"
              }`}
            >
              <div className="space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <h3 className="flex items-center gap-1.5 text-sm font-bold text-ink">
                    <Zap size={15} className="text-accent-fg" />
                    爆款推文拆解与二创
                  </h3>
                  <span className="rounded bg-accent-soft px-1.5 py-0.5 text-[11px] font-semibold text-accent-fg">
                    创作者高频
                  </span>
                </div>
                <div className="grid grid-cols-2 gap-2 text-xs">
                  <label className="text-ink-3">
                    账号角色
                    <select
                      value={sceneRemixRole}
                      onChange={(e) => setSceneRemixRole(e.target.value)}
                      className="mt-1 h-8 w-full rounded-md border border-line-strong bg-surface px-2 text-xs text-ink"
                    >
                      {EXPRESS_ROLES.map(([k, l]) => (
                        <option key={k} value={k}>
                          {l}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="text-ink-3">
                    二创目标格式
                    <select
                      value={sceneRemixTarget}
                      onChange={(e) => setSceneRemixTarget(e.target.value)}
                      className="mt-1 h-8 w-full rounded-md border border-line-strong bg-surface px-2 text-xs text-ink"
                    >
                      {REMIX_TARGET_OPTIONS.map((opt) => (
                        <option key={opt} value={opt}>
                          {opt}
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
                <p className="rounded-lg border border-line bg-subtle/60 p-2.5 text-xs leading-5 text-ink-2 [overflow-wrap:anywhere]">
                  {sceneRemixPrompt}
                </p>
              </div>
              <div className="mt-3 flex flex-wrap gap-2">
                <CopyButton value={sceneRemixPrompt} label="复制二创提示词" />
                <button
                  type="button"
                  onClick={() => openInPlayground("express_remix")}
                  className={`${action} border border-line-strong bg-surface text-ink-2 hover:bg-subtle hover:text-ink`}
                >
                  预览真数据
                </button>
              </div>
            </article>

            {/* Card 2: Topic Deep Dive */}
            <article
              className={`flex flex-col justify-between rounded-xl border p-4 transition ${
                highlightScene === "topic_dive"
                  ? "border-accent bg-accent-soft/20 shadow-sm"
                  : "border-line bg-surface"
              }`}
            >
              <div className="space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <h3 className="flex items-center gap-1.5 text-sm font-bold text-ink">
                    <Search size={15} className="text-accent-fg" />
                    热点事件与竞品深度追踪
                  </h3>
                  <span className="rounded bg-subtle px-1.5 py-0.5 text-[11px] font-medium text-ink-3">
                    含 30 天前情
                  </span>
                </div>
                <div className="grid grid-cols-[minmax(0,1fr)_5.5rem] gap-2 text-xs">
                  <label className="text-ink-3">
                    追踪关键词（公司/模型/产品）
                    <input
                      type="text"
                      value={sceneTopicKeyword}
                      onChange={(e) => setSceneTopicKeyword(e.target.value)}
                      maxLength={60}
                      placeholder="如 Claude Code / DeepSeek / OpenAI"
                      className="mt-1 h-8 w-full rounded-md border border-line-strong bg-surface px-2 text-xs text-ink"
                    />
                  </label>
                  <label className="text-ink-3">
                    回溯窗口
                    <select
                      value={sceneTopicWindow}
                      onChange={(e) => setSceneTopicWindow(e.target.value as "24h" | "7d" | "30d")}
                      className="mt-1 h-8 w-full rounded-md border border-line-strong bg-surface px-2 text-xs text-ink"
                    >
                      <option value="24h">24 小时</option>
                      <option value="7d">7 天</option>
                      <option value="30d">30 天</option>
                    </select>
                  </label>
                </div>
                <p className="rounded-lg border border-line bg-subtle/60 p-2.5 text-xs leading-5 text-ink-2 [overflow-wrap:anywhere]">
                  {sceneTopicPrompt}
                </p>
              </div>
              <div className="mt-3 flex flex-wrap gap-2">
                <CopyButton value={sceneTopicPrompt} label="复制追踪提示词" />
                <button
                  type="button"
                  onClick={() => openInPlayground("topic_dive")}
                  className={`${action} border border-line-strong bg-surface text-ink-2 hover:bg-subtle hover:text-ink`}
                >
                  预览真数据
                </button>
              </div>
            </article>

            {/* Card 3: Creator Daily Picks */}
            <article
              className={`flex flex-col justify-between rounded-xl border p-4 transition ${
                highlightScene === "creator_pick"
                  ? "border-accent bg-accent-soft/20 shadow-sm"
                  : "border-line bg-surface"
              }`}
            >
              <div className="space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <h3 className="flex items-center gap-1.5 text-sm font-bold text-ink">
                    <Sparkles size={15} className="text-accent-fg" />
                    创作者每日选题清单
                  </h3>
                  <span className="rounded bg-subtle px-1.5 py-0.5 text-[11px] font-medium text-ink-3">
                    profile=creator
                  </span>
                </div>
                <div className="grid grid-cols-2 gap-2 text-xs">
                  <label className="text-ink-3">
                    时间窗口
                    <select
                      value={sceneCreatorWindow}
                      onChange={(e) => setSceneCreatorWindow(e.target.value as "24h" | "7d")}
                      className="mt-1 h-8 w-full rounded-md border border-line-strong bg-surface px-2 text-xs text-ink"
                    >
                      <option value="24h">最近 24 小时</option>
                      <option value="7d">最近 7 天</option>
                    </select>
                  </label>
                  <label className="text-ink-3">
                    候选事件数
                    <select
                      value={sceneCreatorLimit}
                      onChange={(e) => setSceneCreatorLimit(e.target.value)}
                      className="mt-1 h-8 w-full rounded-md border border-line-strong bg-surface px-2 text-xs text-ink"
                    >
                      <option value="5">5 条精选</option>
                      <option value="10">10 条精选</option>
                      <option value="15">15 条精选</option>
                    </select>
                  </label>
                </div>
                <p className="rounded-lg border border-line bg-subtle/60 p-2.5 text-xs leading-5 text-ink-2 [overflow-wrap:anywhere]">
                  {sceneCreatorPrompt}
                </p>
              </div>
              <div className="mt-3 flex flex-wrap gap-2">
                <CopyButton value={sceneCreatorPrompt} label="复制选题提示词" />
                <button
                  type="button"
                  onClick={() => openInPlayground("creator_pick")}
                  className={`${action} border border-line-strong bg-surface text-ink-2 hover:bg-subtle hover:text-ink`}
                >
                  预览真数据
                </button>
              </div>
            </article>

            {/* Card 4: Research & Open-source Brief */}
            <article
              className={`flex flex-col justify-between rounded-xl border p-4 transition ${
                highlightScene === "research_brief"
                  ? "border-accent bg-accent-soft/20 shadow-sm"
                  : "border-line bg-surface"
              }`}
            >
              <div className="space-y-3">
                <div className="flex items-center justify-between gap-2">
                  <h3 className="flex items-center gap-1.5 text-sm font-bold text-ink">
                    <BookOpen size={15} className="text-accent-fg" />
                    开源与研究硬核速览
                  </h3>
                  <span className="rounded bg-subtle px-1.5 py-0.5 text-[11px] font-medium text-ink-3">
                    profile=research
                  </span>
                </div>
                <div className="grid grid-cols-1 gap-2 text-xs">
                  <label className="text-ink-3">
                    输出语言
                    <select
                      value={sceneResearchLang}
                      onChange={(e) => setSceneResearchLang(e.target.value as "bi" | "zh" | "en")}
                      className="mt-1 h-8 w-full rounded-md border border-line-strong bg-surface px-2 text-xs text-ink"
                    >
                      <option value="bi">中英双语（保留原始术语与标题）</option>
                      <option value="zh">纯中文摘要</option>
                      <option value="en">English Original</option>
                    </select>
                  </label>
                </div>
                <p className="rounded-lg border border-line bg-subtle/60 p-2.5 text-xs leading-5 text-ink-2 [overflow-wrap:anywhere]">
                  {sceneResearchPrompt}
                </p>
              </div>
              <div className="mt-3 flex flex-wrap gap-2">
                <CopyButton value={sceneResearchPrompt} label="复制研究提示词" />
                <button
                  type="button"
                  onClick={() => openInPlayground("research_brief")}
                  className={`${action} border border-line-strong bg-surface text-ink-2 hover:bg-subtle hover:text-ink`}
                >
                  预览真数据
                </button>
              </div>
            </article>
          </div>
        </div>

        {/* Step 3: Verification & Follow-up Loop */}
        <div className="mt-8 space-y-3">
          <h2 className="flex items-center gap-2 text-sm font-bold text-ink">
            <span className="inline-flex h-5 w-5 items-center justify-center rounded-full bg-accent text-[11px] font-bold text-white">
              3
            </span>
            10 秒验收连接，并生成你的第一篇二创
          </h2>
          <div className="grid gap-3 md:grid-cols-2">
            <div className="flex flex-col justify-between gap-3 rounded-xl border border-line bg-subtle/40 p-3.5">
              <div>
                <div className="flex items-center gap-1.5 text-xs font-bold text-ink">
                  <CheckCircle2 size={14} className="text-emerald-600 dark:text-emerald-400" />
                  首轮验收指令（先查通不通）
                </div>
                <p className="mt-1.5 text-xs leading-5 text-ink-2 [overflow-wrap:anywhere]">
                  {verifyPrompt}
                </p>
              </div>
              <div>
                <CopyButton value={verifyPrompt} label="复制验收指令" variant="secondary" />
              </div>
            </div>
            <div className="flex flex-col justify-between gap-3 rounded-xl border border-line bg-subtle/40 p-3.5">
              <div>
                <div className="flex items-center gap-1.5 text-xs font-bold text-ink">
                  <Sparkles size={14} className="text-accent-fg" />
                  追问二创指令（拿到数据直接出稿）
                </div>
                <p className="mt-1.5 text-xs leading-5 text-ink-2 [overflow-wrap:anywhere]">
                  {followUpPrompt}
                </p>
              </div>
              <div>
                <CopyButton value={followUpPrompt} label="复制追问二创指令" variant="secondary" />
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Live API Playground */}
      <section
        ref={playgroundRef}
        aria-label="实时数据调试台"
        className="page-panel mobile-sheet px-4 pb-5 pt-4 sm:px-6 sm:pt-5 lg:px-8"
      >
        <div className="flex flex-wrap items-center justify-between gap-2 pb-3">
          <div>
            <h2 className="text-base font-bold text-ink">实时数据调试台</h2>
            <p className="text-xs text-ink-3">
              切换任意接口与参数，右侧实时呈现 Agent 实际读到的 Markdown / RSS 原始返回。
            </p>
          </div>
        </div>

        <div
          role="group"
          aria-label="内容类型"
          className="flex gap-4 overflow-x-auto border-b border-line [scrollbar-width:none] [&::-webkit-scrollbar]:hidden sm:gap-6"
        >
          {VIEWS.map(([key, name, Icon]) => (
            <button
              type="button"
              key={key}
              aria-pressed={view === key}
              onClick={() => setView(key)}
              className={`flex h-11 shrink-0 items-center gap-1.5 border-b-2 px-0.5 text-sm font-medium transition-colors hover:text-accent-fg ${
                view === key ? "border-accent text-accent-fg" : "border-transparent text-ink-2"
              }`}
            >
              <Icon size={15} />
              {name}
            </button>
          ))}
        </div>

        <div className="grid md:grid-cols-[minmax(300px,35%)_minmax(0,1fr)]">
          <section
            aria-label="请求参数"
            className="min-w-0 space-y-4 border-b border-line py-5 text-[13px] font-medium text-ink-2 md:border-b-0 md:border-r md:pr-6 lg:pr-8"
          >
            {brief ? (
              <label className="block">
                简报类型
                <select value={period} onChange={(e) => setPeriod(e.target.value)} className={field}>
                  <option value="edition">公开日报 · 最新一期</option>
                  <option value="daily">滚动日报 · 最近 24 小时</option>
                  <option value="weekly">滚动周报 · 最近 7 天</option>
                  <option value="monthly">滚动月报 · 最近 30 天</option>
                </select>
              </label>
            ) : (
              <>
                {(view === "search" || rss || isExpress) && (
                  <label className="block">
                    关键词{view === "search" ? "" : "（可选）"}
                    <input
                      type="search"
                      value={query}
                      onChange={(e) => setQuery(e.target.value)}
                      className={field}
                      placeholder="公司、模型、账号或话题"
                      maxLength={80}
                      required={view === "search"}
                    />
                  </label>
                )}

                <fieldset>
                  <legend>时间范围</legend>
                  <div className="mt-1.5 grid grid-cols-3 rounded-lg bg-subtle p-1">
                    {(
                      [
                        ["24h", "24 小时"],
                        ["7d", "7 天"],
                        ["30d", "30 天"],
                      ] as const
                    ).map(([key, name]) => (
                      <button
                        type="button"
                        key={key}
                        aria-pressed={range === key}
                        onClick={() => setRange(key)}
                        className={`h-8 rounded-md text-xs ${
                          range === key ? "bg-surface font-semibold text-accent-fg shadow-sm" : "hover:text-ink"
                        }`}
                      >
                        {name}
                      </button>
                    ))}
                  </div>
                </fieldset>

                {isExpress ? (
                  <>
                    <div className="grid grid-cols-2 gap-3">
                      <label>
                        账号角色
                        <select
                          value={expressRole}
                          onChange={(e) => setExpressRole(e.target.value)}
                          className={field}
                        >
                          {EXPRESS_ROLES.map(([key, name]) => (
                            <option key={key} value={key}>
                              {name}
                            </option>
                          ))}
                        </select>
                      </label>
                      <label>
                        速递分类
                        <select
                          value={expressCategory}
                          onChange={(e) => setExpressCategory(e.target.value)}
                          className={field}
                        >
                          {EXPRESS_CATEGORIES.map(([key, name]) => (
                            <option key={key} value={key}>
                              {name}
                            </option>
                          ))}
                        </select>
                      </label>
                    </div>
                    <div className="grid grid-cols-[minmax(0,1fr)_6rem] gap-3">
                      <label>
                        排序方式
                        <select
                          value={expressSort}
                          onChange={(e) => setExpressSort(e.target.value as "hot" | "latest")}
                          className={field}
                        >
                          <option value="hot">按重要度 / 热度优先</option>
                          <option value="latest">按发布时间最新</option>
                        </select>
                      </label>
                      <label>
                        返回上限
                        <input
                          type="number"
                          value={limit}
                          onChange={(e) => setLimit(e.target.value)}
                          className={field}
                          inputMode="numeric"
                          aria-invalid={!validLimit}
                          min={1}
                          max={30}
                          required
                        />
                      </label>
                    </div>
                    <label className="inline-flex cursor-pointer items-center gap-2 text-xs text-ink">
                      <input
                        type="checkbox"
                        checked={expressViralOnly}
                        onChange={(e) => setExpressViralOnly(e.target.checked)}
                        className="accent-accent"
                      />
                      仅返回高互动爆款（<code>viral_only=true</code>）
                    </label>
                  </>
                ) : (
                  <div className="grid grid-cols-[minmax(0,1fr)_6rem] gap-3">
                    <label>
                      新闻分类
                      <select value={category} onChange={(e) => setCategory(e.target.value)} className={field}>
                        <option value="">全部分类</option>
                        {Object.entries(CATEGORY_LABELS).map(([key, name]) => (
                          <option key={key} value={key}>
                            {name}
                          </option>
                        ))}
                      </select>
                    </label>
                    <label>
                      返回上限
                      <input
                        type="number"
                        value={limit}
                        onChange={(e) => setLimit(e.target.value)}
                        className={field}
                        inputMode="numeric"
                        aria-invalid={!validLimit}
                        min={1}
                        max={30}
                        placeholder="1–30"
                        required
                      />
                      {!validLimit && (
                        <span role="alert" className="mt-1 block text-xs text-rose-600 dark:text-rose-300">
                          限 1 到 30 条
                        </span>
                      )}
                    </label>
                  </div>
                )}
              </>
            )}

            {(supportsProfile || supportsLang) && (
              <div className="grid grid-cols-2 gap-3">
                {supportsProfile && (
                  <label>
                    读者视角 (profile)
                    <select
                      value={profile}
                      onChange={(e) => setProfile(e.target.value as "news" | "creator" | "research")}
                      className={field}
                    >
                      <option value="news">新闻速览 (news)</option>
                      <option value="creator">创作者选题 (creator)</option>
                      <option value="research">研究工程 (research)</option>
                    </select>
                  </label>
                )}
                {supportsLang && (
                  <label>
                    输出语言 (lang)
                    <select
                      value={lang}
                      onChange={(e) => setLang(e.target.value as "zh" | "en" | "bi")}
                      className={field}
                    >
                      <option value="zh">中文 (zh)</option>
                      <option value="bi">中英双语 (bi)</option>
                      <option value="en">英文原文 (en)</option>
                    </select>
                  </label>
                )}
              </div>
            )}

            <div>
              <h3 className="flex items-center justify-between text-xs font-semibold text-ink-2">
                {rss ? "订阅地址" : "请求地址"}
                <span className="font-mono text-[11px] text-ink-3">GET · {rss ? "XML" : "Markdown"}</span>
              </h3>
              <code className="mt-1.5 block min-h-14 select-all rounded-lg bg-subtle p-3 text-xs leading-5 text-ink [overflow-wrap:anywhere]">
                {playgroundUrl || "—"}
              </code>
              <div className="mt-2.5 flex gap-2">
                <CopyButton
                  key={playgroundUrl}
                  value={playgroundUrl}
                  label={rss ? "复制订阅地址" : "复制接口地址"}
                />
                {playgroundUrl && (
                  <a
                    href={playgroundUrl}
                    className={`${action} border border-line-strong bg-surface text-ink-2 hover:bg-subtle hover:text-ink`}
                    target="_blank"
                    rel="noreferrer"
                  >
                    打开 <ArrowUpRight size={15} />
                  </a>
                )}
              </div>
            </div>
          </section>

          <section aria-label="返回内容" className="min-w-0 pt-4 md:pl-6 lg:pl-8">
            <div className="mb-3 flex items-center justify-between">
              <h3 className="flex items-center gap-2 text-sm font-semibold text-ink">
                {rss ? "订阅预览" : "实时响应预览"}
              </h3>
              <div className="flex items-center gap-1">
                <button
                  className={`tool-button ${raw ? "bg-accent-soft text-accent-fg" : ""}`}
                  aria-pressed={raw}
                  aria-label="查看源码"
                  title={raw ? "返回渲染预览" : "查看 Markdown 源码"}
                  onClick={() => setRaw(!raw)}
                >
                  {raw ? <BookOpen size={17} /> : <Code2 size={17} />}
                </button>
                <button
                  className="tool-button disabled:opacity-40"
                  title="刷新预览"
                  aria-label="刷新预览"
                  disabled={!playgroundUrl}
                  onClick={() => setRefresh((n) => n + 1)}
                >
                  <RefreshCw size={16} />
                </button>
              </div>
            </div>
            <div
              key={`${refresh}:${playgroundUrl}`}
              className="min-h-40 pb-3 md:h-[max(420px,calc(100dvh-360px))] md:overflow-y-auto md:pr-4"
            >
              {origin &&
                (playgroundUrl ? (
                  <Preview
                    url={playgroundUrl}
                    rss={rss}
                    raw={raw}
                    expand={!brief && range === "24h" ? () => setRange("7d") : undefined}
                  />
                ) : (
                  <p role="status" className="text-sm text-ink-3">
                    {!validLimit ? "等待有效的返回上限" : "请输入搜索关键词"}
                  </p>
                ))}
            </div>
          </section>
        </div>
      </section>
    </div>
  );
}
