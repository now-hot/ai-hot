"use client";

import { useEffect, useMemo, useState } from "react";
import Link from "next/link";
import {
  BookMarked,
  Check,
  Copy,
  Download,
  FilePlus2,
  PenTool,
  Plus,
  RotateCcw,
  Save,
  Search,
  SlidersHorizontal,
  Sparkles,
  Trash2,
  Upload,
  Wand2,
  X,
} from "lucide-react";
import { apiFetch, PUBLIC_SITE, formatRelativeTime } from "@/lib/api";
import type { AiSettings, ContentSkill, EventCard, GeneratedPost } from "@/lib/types";

const LOCAL_POSTS = "aihot.posts.v1";

const PLATFORM_META: Record<string, { label: string; badgeClass: string }> = {
  x_thread: {
    label: "X / Twitter 串推",
    badgeClass: "border-stone-500/30 bg-stone-500/10 text-ink",
  },
  wechat: {
    label: "微信公众号",
    badgeClass: "border-emerald-600/30 bg-emerald-500/10 text-emerald-800 dark:text-emerald-300",
  },
  xiaohongshu: {
    label: "小红书笔记",
    badgeClass: "border-rose-500/30 bg-rose-500/10 text-rose-800 dark:text-rose-300",
  },
  short_video: {
    label: "短视频脚本",
    badgeClass: "border-amber-600/30 bg-amber-500/10 text-amber-800 dark:text-amber-300",
  },
  newsletter: {
    label: "深度专栏 / 测评",
    badgeClass: "border-teal-600/30 bg-teal-500/10 text-teal-800 dark:text-teal-300",
  },
  custom: {
    label: "自定义渠道",
    badgeClass: "border-indigo-500/30 bg-indigo-500/10 text-indigo-800 dark:text-indigo-300",
  },
};

const STATUS_LABELS: Record<string, string> = {
  draft: "草稿",
  ready: "待发布",
  published: "已发布",
  archived: "已归档知拾",
};

const SAMPLE_SKILL_MD = `---
name: 知乎硬核技术回答
slug: zhihu-tech-answer
platform: newsletter
description: 适合在知乎回答「如何评价某某模型/工具发布」的专业长文回答
tone: 理性客观、有实测依据、善用类比
target_audience: 程序员、学生与科技从业者
max_length: 1800
banned_words: [震惊, 炸裂, 彻底完蛋]
hashtags: [#人工智能, #大模型, #AI编程]
---

## System Prompt
你是一位拥有 10 年工程经验的 AI 系统架构师，正在知乎回答一个关于最新 AI 技术进展的热门问题。
先亮明「谢邀，结论先行：...」的一句话核心判断，再分维度用事实数据、工程实测和社区正反意见把问题讲透，最后给出不同角色（个人开发者 / 企业技术团队）的务实建议。

## Output Structure
- 一句话结论（先给明确态度）
- 拆解核心变化（有哪些真进步，哪些是营销话术）
- 工程成本与社区一线反馈
- 实操建议与后续观察点
`;

export function StudioClient({
  initialSkills,
  initialPosts,
  initialEvents,
  initialAi,
  preselectedEvent,
  preselectedSkillSlug,
  initialTab = "compose",
}: {
  initialSkills: ContentSkill[];
  initialPosts: GeneratedPost[];
  initialEvents: EventCard[];
  initialAi: AiSettings | null;
  preselectedEvent: EventCard | null;
  preselectedSkillSlug: string;
  initialTab?: "compose" | "skills";
}) {
  const [tab, setTab] = useState<"compose" | "skills">(initialTab);
  const [skills, setSkills] = useState<ContentSkill[]>(initialSkills);
  const [posts, setPosts] = useState<GeneratedPost[]>(initialPosts);

  // Composer state
  const mergedEvents = useMemo(() => {
    if (!preselectedEvent) return initialEvents;
    if (initialEvents.some((e) => e.id === preselectedEvent.id)) return initialEvents;
    return [preselectedEvent, ...initialEvents];
  }, [initialEvents, preselectedEvent]);

  const [selectedEventIds, setSelectedEventIds] = useState<string[]>(
    preselectedEvent ? [preselectedEvent.id] : mergedEvents[0] ? [mergedEvents[0].id] : []
  );
  const [eventFilter, setEventFilter] = useState("");
  const defaultSkill = useMemo(() => {
    if (preselectedSkillSlug) {
      const m = initialSkills.find((s) => s.slug === preselectedSkillSlug || s.id === preselectedSkillSlug);
      if (m) return m.id;
    }
    return initialSkills.find((s) => s.enabled)?.id || initialSkills[0]?.id || "";
  }, [initialSkills, preselectedSkillSlug]);
  const [selectedSkillId, setSelectedSkillId] = useState<string>(defaultSkill);
  const [customTopic, setCustomTopic] = useState("");
  const [extraInstruction, setExtraInstruction] = useState("");
  const [generating, setGenerating] = useState(false);

  // Active post editor state
  const [activePost, setActivePost] = useState<GeneratedPost | null>(initialPosts[0] || null);
  const [editTitle, setEditTitle] = useState(initialPosts[0]?.title || "");
  const [editContent, setEditContent] = useState(initialPosts[0]?.content_md || "");
  const [editStatus, setEditStatus] = useState(initialPosts[0]?.status || "draft");
  const [editorMode, setEditorMode] = useState<"preview" | "edit">("preview");
  const [savingPost, setSavingPost] = useState(false);
  const [archivingPost, setArchivingPost] = useState(false);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ type: "ok" | "err"; text: string } | null>(null);

  // Skill editor state
  const [editingSkillId, setEditingSkillId] = useState<string | "new">(initialSkills[0]?.id || "new");
  const initSkillObj = initialSkills[0] || null;
  const [skName, setSkName] = useState(initSkillObj?.name || "");
  const [skDesc, setSkDesc] = useState(initSkillObj?.description || "");
  const [skPlatform, setSkPlatform] = useState(initSkillObj?.platform || "x_thread");
  const [skTone, setSkTone] = useState(initSkillObj?.tone || "克制专业");
  const [skAudience, setSkAudience] = useState(initSkillObj?.target_audience || "AI 开发者与科技读者");
  const [skPrompt, setSkPrompt] = useState(initSkillObj?.system_prompt || "");
  const [skStructure, setSkStructure] = useState(initSkillObj?.output_structure || "");
  const [skExample, setSkExample] = useState(initSkillObj?.example_output || "");
  const [skMaxLen, setSkMaxLen] = useState(initSkillObj?.rules_json?.max_length || 1500);
  const [skBanned, setSkBanned] = useState((initSkillObj?.rules_json?.banned_words || []).join(", "));
  const [skHashtags, setSkHashtags] = useState((initSkillObj?.rules_json?.hashtags || []).join(", "));
  const [skIncludeSources, setSkIncludeSources] = useState(initSkillObj?.rules_json?.include_sources ?? true);
  const [skIncludeOpinions, setSkIncludeOpinions] = useState(initSkillObj?.rules_json?.include_opinions ?? true);
  const [skIncludeRepo, setSkIncludeRepo] = useState(initSkillObj?.rules_json?.include_repo_metrics ?? true);
  const [skEnabled, setSkEnabled] = useState(initSkillObj?.enabled ?? true);
  const [savingSkill, setSavingSkill] = useState(false);
  const [showImportModal, setShowImportModal] = useState(false);
  const [importMd, setImportMd] = useState(SAMPLE_SKILL_MD);
  const [importRefs, setImportRefs] = useState<{ filename: string; content: string }[]>([]);

  const aiSettings = initialAi;
  const aiReady = Boolean(aiSettings?.enabled && (aiSettings.has_api_key || aiSettings.provider_preset === "ollama"));

  const filteredEvents = useMemo(() => {
    const q = eventFilter.trim().toLowerCase();
    if (!q) return mergedEvents.slice(0, 24);
    return mergedEvents
      .filter(
        (e) =>
          (e.title_zh || "").toLowerCase().includes(q) ||
          e.title.toLowerCase().includes(q) ||
          (e.entities_json || []).some((ent) => ent.toLowerCase().includes(q))
      )
      .slice(0, 24);
  }, [mergedEvents, eventFilter]);

  function loadPostIntoEditor(p: GeneratedPost) {
    setActivePost(p);
    setEditTitle(p.title);
    setEditContent(p.content_md);
    setEditStatus(p.status);
  }

  useEffect(() => {
    if (!PUBLIC_SITE) return;
    try {
      const stored = JSON.parse(localStorage.getItem(LOCAL_POSTS) || "[]");
      if (!Array.isArray(stored)) return;
      const local = stored.filter((p) => p?.id && typeof p.content_md === "string" && Array.isArray(p.source_event_ids_json));
      setPosts(local);
      if (local.length) loadPostIntoEditor(local[0]);
    } catch {
      setNotice({ type: "err", text: "无法读取此浏览器中的稿件。" });
    }
  }, []);

  function saveLocalPosts(next: GeneratedPost[]) {
    try {
      localStorage.setItem(LOCAL_POSTS, JSON.stringify(next));
      setPosts(next);
      return true;
    } catch {
      setNotice({ type: "err", text: "无法更新此浏览器中的稿件，请先导出备份。" });
      return false;
    }
  }

  function loadSkillIntoEditor(s: ContentSkill | null) {
    if (!s) {
      setEditingSkillId("new");
      setSkName("");
      setSkDesc("");
      setSkPlatform("x_thread");
      setSkTone("克制专业、有工程视角");
      setSkAudience("AI 开发者与科技从业者");
      setSkPrompt("请基于提供的 AI 行业事实与社区观点，输出一篇观点鲜明、数据扎实、拒绝标题党的中文帖子。");
      setSkStructure("1. 核心结论\n2. 关键事实与数字\n3. 社区正反反馈\n4. 我的判断与出处链接");
      setSkExample("");
      setSkMaxLen(1500);
      setSkBanned("震惊, 炸了, 王炸");
      setSkHashtags("#AI, #LLM");
      setSkIncludeSources(true);
      setSkIncludeOpinions(true);
      setSkIncludeRepo(true);
      setSkEnabled(true);
      return;
    }
    setEditingSkillId(s.id);
    setSkName(s.name);
    setSkDesc(s.description);
    setSkPlatform(s.platform);
    setSkTone(s.tone);
    setSkAudience(s.target_audience);
    setSkPrompt(s.system_prompt);
    setSkStructure(s.output_structure);
    setSkExample(s.example_output || "");
    setSkMaxLen(s.rules_json?.max_length || 1500);
    setSkBanned((s.rules_json?.banned_words || []).join(", "));
    setSkHashtags((s.rules_json?.hashtags || []).join(", "));
    setSkIncludeSources(s.rules_json?.include_sources ?? true);
    setSkIncludeOpinions(s.rules_json?.include_opinions ?? true);
    setSkIncludeRepo(s.rules_json?.include_repo_metrics ?? true);
    setSkEnabled(s.enabled);
  }

  function toggleEventPick(id: string) {
    setSelectedEventIds((prev) =>
      prev.includes(id) ? prev.filter((x) => x !== id) : [...prev.slice(0, 5), id]
    );
  }

  async function handleGenerate() {
    if (!selectedSkillId) {
      setNotice({ type: "err", text: "请先选择一个写作 Skill。" });
      return;
    }
    if (selectedEventIds.length === 0 && !customTopic.trim()) {
      setNotice({ type: "err", text: "请至少勾选 1 条热点素材，或在下方输入自定义选题。" });
      return;
    }
    setGenerating(true);
    setNotice(null);
    try {
      const res = await apiFetch("/api/studio/generate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          skill_id: selectedSkillId,
          event_ids: selectedEventIds,
          custom_topic: customTopic,
          extra_instruction: extraInstruction,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        setNotice({ type: "err", text: typeof data.detail === "string" ? data.detail : "稿件生成失败，请稍后再试。" });
        return;
      }
      const created: GeneratedPost = data;
      loadPostIntoEditor(created);
      if (PUBLIC_SITE) {
        if (saveLocalPosts([created, ...posts])) setNotice({ type: "ok", text: "草稿已保存在此浏览器。" });
        return;
      }
      setPosts((prev) => [created, ...prev]);
      setSkills((prev) =>
        prev.map((s) => (s.id === created.skill_id ? { ...s, usage_count: s.usage_count + 1 } : s))
      );
      setNotice({
        type: "ok",
        text: created.metadata_json?.ai_enhanced
          ? `已使用 ${created.metadata_json.model_used} + 「${created.skill_name}」完成出稿，可直接精修或一键复制发布！`
          : `已按「${created.skill_name}」模板生成零 Key 结构化草稿（在设置启用 DeepSeek 可获更深度润色）。`,
      });
    } catch {
      setNotice({ type: "err", text: "请求失败，无法连接后端服务。" });
    } finally {
      setGenerating(false);
    }
  }

  async function handleSavePost(statusOverride?: string) {
    if (!activePost) return;
    setSavingPost(true);
    setNotice(null);
    const nextStatus = statusOverride ?? editStatus;
    try {
      if (PUBLIC_SITE) {
        const updated = { ...activePost, title: editTitle, content_md: editContent, status: nextStatus, updated_at: new Date().toISOString() };
        if (saveLocalPosts([updated, ...posts.filter((p) => p.id !== updated.id)])) {
          loadPostIntoEditor(updated);
          setNotice({ type: "ok", text: "稿件已保存在此浏览器。" });
        }
        return;
      }
      const res = await apiFetch(`/api/studio/posts/${activePost.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title: editTitle,
          content_md: editContent,
          status: nextStatus,
        }),
      });
      if (res.ok) {
        const updated: GeneratedPost = await res.json();
        setPosts((prev) => prev.map((p) => (p.id === updated.id ? updated : p)));
        loadPostIntoEditor(updated);
        setNotice({ type: "ok", text: "稿件修改已保存。" });
      }
    } finally {
      setSavingPost(false);
    }
  }

  async function handleDeletePost(id: string) {
    if (!confirm("确认删除这篇稿件？")) return;
    const next = posts.filter((p) => p.id !== id);
    if (PUBLIC_SITE) {
      if (!saveLocalPosts(next)) return;
      setNotice(null);
    } else {
      const res = await apiFetch(`/api/studio/posts/${id}`, { method: "DELETE" });
      if (!res.ok) return;
      setPosts(next);
    }
    if (activePost?.id === id) {
      if (next[0]) loadPostIntoEditor(next[0]);
      else {
        setActivePost(null);
        setEditTitle("");
        setEditContent("");
      }
    }
  }

  async function handleArchivePostGlean() {
    if (!activePost) return;
    setArchivingPost(true);
    setNotice(null);
    try {
      const res = await apiFetch(`/api/studio/posts/${activePost.id}/archive-glean`, { method: "POST" });
      const data = await res.json();
      if (!res.ok) {
        setNotice({ type: "err", text: data.detail || "归档失败，请先在「设置与知拾」配置写入令牌。" });
        return;
      }
      setEditStatus("archived");
      setPosts((prev) => prev.map((p) => (p.id === activePost.id ? { ...p, status: "archived" } : p)));
      setNotice({ type: "ok", text: `稿件已同步归档至知拾文档库（documentId: ${data.archive?.document_id}）。` });
    } finally {
      setArchivingPost(false);
    }
  }

  async function handleSaveSkill() {
    if (!skName.trim() || !skPrompt.trim()) {
      setNotice({ type: "err", text: "Skill 名称和核心 System Prompt 不能为空。" });
      return;
    }
    setSavingSkill(true);
    setNotice(null);
    const rules_json = {
      max_length: Number(skMaxLen) || 1500,
      include_sources: skIncludeSources,
      include_opinions: skIncludeOpinions,
      include_repo_metrics: skIncludeRepo,
      banned_words: skBanned
        .split(/[,，]/)
        .map((s) => s.trim())
        .filter(Boolean),
      hashtags: skHashtags
        .split(/[,，\s]+/)
        .map((s) => s.trim())
        .filter(Boolean),
      language: "zh",
    };

    try {
      const isNew = editingSkillId === "new";
      const url = isNew ? "/api/studio/skills" : `/api/studio/skills/${editingSkillId}`;
      const res = await apiFetch(url, {
        method: isNew ? "POST" : "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: skName,
          description: skDesc,
          platform: skPlatform,
          tone: skTone,
          target_audience: skAudience,
          system_prompt: skPrompt,
          output_structure: skStructure,
          example_output: skExample,
          rules_json,
          enabled: skEnabled,
        }),
      });
      const data = await res.json();
      if (!res.ok) {
        setNotice({ type: "err", text: data.detail || "保存 Skill 失败" });
        return;
      }
      const saved: ContentSkill = data;
      if (isNew) {
        setSkills((prev) => [...prev, saved]);
        setSelectedSkillId(saved.id);
      } else {
        setSkills((prev) => prev.map((s) => (s.id === saved.id ? saved : s)));
      }
      loadSkillIntoEditor(saved);
      setNotice({ type: "ok", text: `Skill「${saved.name}」已保存并生效！` });
    } finally {
      setSavingSkill(false);
    }
  }

  async function handleToggleSkillEnabled(skill: ContentSkill) {
    const res = await apiFetch(`/api/studio/skills/${skill.id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ enabled: !skill.enabled }),
    });
    if (res.ok) {
      const updated: ContentSkill = await res.json();
      setSkills((prev) => prev.map((s) => (s.id === updated.id ? updated : s)));
      if (editingSkillId === updated.id) setSkEnabled(updated.enabled);
    }
  }

  async function handleResetSkill(id: string) {
    if (!confirm("将此内置 Skill 恢复为官方默认 Prompt 与规则？")) return;
    const res = await apiFetch(`/api/studio/skills/${id}/reset`, { method: "POST" });
    if (res.ok) {
      const updated: ContentSkill = await res.json();
      setSkills((prev) => prev.map((s) => (s.id === updated.id ? updated : s)));
      loadSkillIntoEditor(updated);
      setNotice({ type: "ok", text: `已重置「${updated.name}」为默认配置。` });
    }
  }

  async function handleDeleteSkill(id: string) {
    if (!confirm("确认删除此自定义 Skill？")) return;
    const res = await apiFetch(`/api/studio/skills/${id}`, { method: "DELETE" });
    if (res.ok) {
      const next = skills.filter((s) => s.id !== id);
      setSkills(next);
      loadSkillIntoEditor(next[0] || null);
      setNotice({ type: "ok", text: "自定义 Skill 已删除。" });
    }
  }

  async function handleSkillFileUpload(files: FileList | null) {
    if (!files || files.length === 0) return;
    const loaded: { name: string; content: string }[] = [];
    for (const f of Array.from(files)) {
      if (!/\.(md|markdown|txt)$/i.test(f.name)) continue;
      const text = await f.text();
      loaded.push({ name: f.name, content: text });
    }
    if (loaded.length === 0) {
      setNotice({ type: "err", text: "请选择 .md / .markdown / .txt 格式的 Skill 文件。" });
      return;
    }
    // Prioritize SKILL.md as main file; treat additional .md files as companion references
    const mainIdx = loaded.findIndex((x) => /^skill\.md$/i.test(x.name));
    const mainFile = loaded[mainIdx >= 0 ? mainIdx : 0];
    const others = loaded.filter((x) => x !== mainFile).map((x) => ({ filename: x.name, content: x.content }));
    setImportMd(mainFile.content);
    setImportRefs(others);
  }

  async function handleImportSkillMd() {
    setSavingSkill(true);
    setNotice(null);
    try {
      const res = await apiFetch("/api/studio/skills/import-md", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ markdown: importMd, references: importRefs }),
      });
      const data = await res.json();
      if (!res.ok) {
        setNotice({ type: "err", text: data.detail || "导入 SKILL.md 失败" });
        return;
      }
      const created: ContentSkill = data;
      setSkills((prev) => [...prev, created]);
      loadSkillIntoEditor(created);
      setSelectedSkillId(created.id);
      setImportRefs([]);
      setShowImportModal(false);
      setNotice({ type: "ok", text: `成功通过 SKILL.md 导入技能「${created.name}」！` });
    } finally {
      setSavingSkill(false);
    }
  }

  async function handleExportSkillMd(id: string) {
    const res = await apiFetch(`/api/studio/skills/${id}/export-md`);
    if (res.ok) {
      const data = await res.json();
      await navigator.clipboard?.writeText(data.markdown);
      setNotice({ type: "ok", text: `已将 ${data.filename} 完整内容复制到剪贴板，可直接分享或复用！` });
    }
  }

  function toPlainPostText(md: string): string {
    return md
      .replace(/^#{1,4}\s+/gm, "")
      .replace(/\*\*(.+?)\*\*/g, "$1")
      .replace(/`([^`]+)`/g, "$1")
      .replace(/\[([^\]]+)\]\(([^)]+)\)/g, "$1 ($2)")
      .replace(/\n{3,}/g, "\n\n")
      .trim();
  }

  async function copyText(key: string, text: string) {
    await navigator.clipboard?.writeText(text);
    setCopiedKey(key);
    setTimeout(() => setCopiedKey(null), 1600);
  }

  const currentEditingSkill = editingSkillId === "new" ? null : skills.find((s) => s.id === editingSkillId) || null;
  const enabledSkills = skills.filter((s) => s.enabled);

  return (
    <div className="space-y-5">
      {/* Studio Header */}
      <section className="rounded-2xl border border-line bg-surface p-5 shadow-card sm:p-6">
        <div className="flex flex-col justify-between gap-4 sm:flex-row sm:items-center">
          <div>
            <div className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-accent-fg">
              <PenTool className="h-4 w-4" />
              {PUBLIC_SITE ? "CONTENT STUDIO" : "AI CONTENT STUDIO & CONFIGURABLE SKILLS"}
            </div>
            <h1 className="font-editorial mt-1 text-2xl font-bold text-ink">
              {PUBLIC_SITE ? "发帖工坊" : "AI 内容创作工坊与写作 Skills 中心"}
            </h1>
            <p className="mt-1 text-xs leading-relaxed text-ink-2">
              {PUBLIC_SITE
                ? "稿件仅保存在此浏览器。"
                : "基于站内已验证新闻、GitHub README 深挖与多立场热评，套用可自定义的写作 Skills，一键输出 X 串推、公众号长文、小红书图文、短视频脚本与开源测评"}
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <span
              className={`rounded-full border px-2.5 py-1 text-[11px] font-semibold ${
                aiReady
                  ? "border-emerald-500/35 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
                  : "border-line bg-subtle text-ink-3"
              }`}
            >
              {PUBLIC_SITE
                ? "内置模板"
                : aiReady ? `AI 引擎就绪 · ${aiSettings?.model}` : "零 Key 模板模式（可去设置配 DeepSeek）"}
            </span>

            {!PUBLIC_SITE && <div className="flex rounded-xl border border-line bg-subtle p-0.5 text-xs">
              <button
                type="button"
                onClick={() => setTab("compose")}
                className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-semibold transition ${
                  tab === "compose" ? "bg-surface text-accent-fg shadow-sm" : "text-ink-3 hover:text-ink"
                }`}
              >
                <Wand2 className="h-3.5 w-3.5" />
                帖子生成工坊
              </button>
              <button
                type="button"
                onClick={() => setTab("skills")}
                className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 font-semibold transition ${
                  tab === "skills" ? "bg-surface text-accent-fg shadow-sm" : "text-ink-3 hover:text-ink"
                }`}
              >
                <SlidersHorizontal className="h-3.5 w-3.5" />
                Skills 技能配置 ({skills.length})
              </button>
            </div>}
          </div>
        </div>

        {notice && (
          <div
            className={`mt-3.5 flex items-center justify-between rounded-xl border px-3.5 py-2.5 text-xs ${
              notice.type === "ok"
                ? "border-emerald-500/35 bg-emerald-500/10 text-emerald-800 dark:text-emerald-200"
                : "border-rose-500/35 bg-rose-500/10 text-rose-800 dark:text-rose-200"
            }`}
          >
            <span>{notice.text}</span>
            <button type="button" onClick={() => setNotice(null)} className="opacity-70 hover:opacity-100">
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        )}
      </section>

      {/* ==================== TAB 1: POST COMPOSER ==================== */}
      {PUBLIC_SITE || tab === "compose" ? (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          {/* LEFT: Material Picker + Skill Selector + Angle */}
          <div className="space-y-4 lg:col-span-5">
            {/* Step 1: Select Events */}
            <section className="rounded-2xl border border-line bg-surface p-4 shadow-card">
              <div className="flex items-center justify-between gap-2">
                <h2 className="text-xs font-bold uppercase tracking-wider text-ink">
                  1. 选择站内情报素材（已选 {selectedEventIds.length} 条，支持多选合集）
                </h2>
                {selectedEventIds.length > 0 && (
                  <button
                    type="button"
                    onClick={() => setSelectedEventIds([])}
                    className="text-[11px] text-ink-3 hover:text-accent-fg"
                  >
                    清空
                  </button>
                )}
              </div>

              {selectedEventIds.length > 0 && (
                <div className="mt-2.5 flex flex-wrap gap-1.5">
                  {selectedEventIds.map((eid) => {
                    const ev = mergedEvents.find((x) => x.id === eid);
                    return (
                      <span
                        key={eid}
                        className="inline-flex max-w-full items-center gap-1 rounded-lg border border-accent/35 bg-accent-soft px-2 py-1 text-[11px] font-medium text-accent-fg"
                      >
                        <span className="truncate max-w-[230px]">{ev?.title_zh || ev?.title || eid}</span>
                        <button type="button" onClick={() => toggleEventPick(eid)}>
                          <X className="h-3 w-3" />
                        </button>
                      </span>
                    );
                  })}
                </div>
              )}

              <div className="relative mt-2.5">
                <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-ink-3" />
                <input
                  type="text"
                  value={eventFilter}
                  onChange={(e) => setEventFilter(e.target.value)}
                  placeholder="筛选热点事件、GitHub 开源项目或模型名..."
                  className="w-full rounded-lg border border-line bg-subtle/80 py-1.5 pl-8 pr-2.5 text-xs text-ink placeholder:text-ink-3 focus:border-accent focus:bg-surface focus:outline-none"
                />
              </div>

              <div className="mt-2 max-h-52 space-y-1 overflow-y-auto pr-1">
                {filteredEvents.map((ev) => {
                  const checked = selectedEventIds.includes(ev.id);
                  return (
                    <button
                      key={ev.id}
                      type="button"
                      onClick={() => toggleEventPick(ev.id)}
                      className={`flex w-full items-start gap-2 rounded-xl border px-2.5 py-2 text-left transition ${
                        checked
                          ? "border-accent/50 bg-accent-soft/60"
                          : "border-transparent bg-subtle/40 hover:border-line hover:bg-subtle"
                      }`}
                    >
                      <span
                        className={`mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center rounded border text-[10px] ${
                          checked
                            ? "border-accent bg-accent text-white"
                            : "border-line-strong bg-surface text-transparent"
                        }`}
                      >
                        <Check className="h-3 w-3" />
                      </span>
                      <div className="min-w-0 flex-1">
                        <div className="line-clamp-1 text-xs font-semibold text-ink">
                          {ev.title_zh || ev.title}
                        </div>
                        <div className="mt-0.5 flex items-center gap-2 text-[10px] text-ink-3">
                          <span>{ev.source_names?.[0] || "AI HOT"}</span>
                          <span>·</span>
                          <span>热度 {Math.round(ev.heat_score)}</span>
                        </div>
                      </div>
                    </button>
                  );
                })}
              </div>

              <div className="mt-3 border-t border-line pt-2.5">
                <label className="block text-[11px] font-medium text-ink-3">
                  或补充自定义主题 / 外部笔记（可选）
                </label>
                <textarea
                  rows={2}
                  value={customTopic}
                  onChange={(e) => setCustomTopic(e.target.value)}
                  placeholder="如果不选站内事件，也可直接粘贴一段新闻原文、数据或想法..."
                  className="mt-1 w-full rounded-xl border border-line bg-subtle/70 px-3 py-2 text-xs text-ink placeholder:text-ink-3 focus:border-accent focus:bg-surface focus:outline-none"
                />
              </div>
            </section>

            {/* Step 2: Pick Skill */}
            <section className="rounded-2xl border border-line bg-surface p-4 shadow-card">
              <div className="flex items-center justify-between gap-2">
                <h2 className="text-xs font-bold uppercase tracking-wider text-ink">
                  2. 选择输出 Skill 技能
                </h2>
                {!PUBLIC_SITE && <button
                  type="button"
                  onClick={() => {
                    const cur = skills.find((s) => s.id === selectedSkillId) || skills[0] || null;
                    loadSkillIntoEditor(cur);
                    setTab("skills");
                  }}
                  className="text-[11px] font-semibold text-accent-fg hover:underline"
                >
                  自定义 / 配置 Skills →
                </button>}
              </div>

              <div className="mt-2.5 grid grid-cols-1 gap-2 sm:grid-cols-2">
                {enabledSkills.map((s) => {
                  const active = s.id === selectedSkillId;
                  const pm = PLATFORM_META[s.platform] || PLATFORM_META.custom;
                  return (
                    <button
                      key={s.id}
                      type="button"
                      onClick={() => setSelectedSkillId(s.id)}
                      className={`rounded-xl border p-3 text-left transition ${
                        active
                          ? "border-accent bg-accent-soft/70 shadow-sm"
                          : "border-line bg-subtle/40 hover:border-line-strong hover:bg-subtle"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-1">
                        <span className={`rounded border px-1.5 py-0.5 text-[10px] font-bold ${pm.badgeClass}`}>
                          {pm.label}
                        </span>
                        {!PUBLIC_SITE && <span className="font-mono-num text-[10px] text-ink-3">已用 {s.usage_count}</span>}
                      </div>
                      <div className="mt-1.5 text-xs font-bold text-ink">{s.name}</div>
                      <p className="mt-0.5 line-clamp-2 text-[11px] leading-snug text-ink-2">{s.description}</p>
                    </button>
                  );
                })}
              </div>

              <div className="mt-3">
                <label className="block text-[11px] font-medium text-ink-3">
                  3. 本次特别指令 / 个人感悟切入点（可选）
                </label>
                <textarea
                  rows={2}
                  value={extraInstruction}
                  onChange={(e) => setExtraInstruction(e.target.value)}
                  placeholder="例如：多强调开源生态与成本对比；结尾顺带引导读者体验我的独立产品..."
                  className="mt-1 w-full rounded-xl border border-line bg-subtle/70 px-3 py-2 text-xs text-ink placeholder:text-ink-3 focus:border-accent focus:bg-surface focus:outline-none"
                />
              </div>

              <button
                type="button"
                disabled={generating}
                onClick={handleGenerate}
                className="mt-3.5 inline-flex w-full items-center justify-center gap-2 rounded-xl bg-accent px-4 py-2.5 text-sm font-bold text-white shadow-sm transition hover:opacity-90 disabled:opacity-60"
              >
                <Sparkles className={`h-4 w-4 ${generating ? "animate-spin" : ""}`} />
                {generating ? "正在融合新闻、热评与 Skill 生成帖子..." : "立即按 Skill 生成帖子"}
              </button>
            </section>
          </div>

          {/* RIGHT: Draft Editor + Hooks + Cover Prompt + History */}
          <div className="space-y-4 lg:col-span-7">
            {/* Recent Drafts Strip */}
            {posts.length > 0 && (
              <div className="flex items-center gap-2 overflow-x-auto rounded-2xl border border-line bg-surface px-3.5 py-2.5 shadow-card">
                <span className="shrink-0 text-[11px] font-bold text-ink-3">历史稿件 ({posts.length})：</span>
                {(PUBLIC_SITE ? posts : posts.slice(0, 12)).map((p) => {
                  const active = activePost?.id === p.id;
                  return (
                    <button
                      key={p.id}
                      type="button"
                      onClick={() => loadPostIntoEditor(p)}
                      className={`inline-flex shrink-0 items-center gap-1.5 rounded-lg border px-2.5 py-1 text-xs transition ${
                        active
                          ? "border-accent bg-accent-soft font-semibold text-accent-fg"
                          : "border-line bg-subtle/60 text-ink-2 hover:text-ink"
                      }`}
                    >
                      <span className="max-w-[160px] truncate">{p.title}</span>
                      <span className="text-[10px] opacity-70">{STATUS_LABELS[p.status] || p.status}</span>
                    </button>
                  );
                })}
              </div>
            )}

            <section className="rounded-2xl border border-line bg-surface p-5 shadow-card sm:p-6">
              {activePost ? (
                <div className="space-y-4">
                  {/* Top Post Toolbar */}
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-3">
                    <div className="flex flex-wrap items-center gap-2">
                      <span
                        className={`rounded-md border px-2 py-0.5 text-[11px] font-bold ${
                          (PLATFORM_META[activePost.platform] || PLATFORM_META.custom).badgeClass
                        }`}
                      >
                        {activePost.skill_name}
                      </span>
                      <span className="font-mono-num text-[11px] text-ink-3">
                        {editContent.length} 字 · {activePost.metadata_json?.model_used || "template"} ·{" "}
                        {formatRelativeTime(activePost.updated_at)}
                      </span>
                    </div>

                    <div className="flex flex-wrap items-center gap-1.5">
                      <select
                        value={editStatus}
                        onChange={(e) => {
                          setEditStatus(e.target.value);
                          void handleSavePost(e.target.value);
                        }}
                        className="rounded-lg border border-line bg-subtle px-2 py-1 text-xs text-ink"
                      >
                        <option value="draft">草稿</option>
                        <option value="ready">待发布</option>
                        <option value="published">已发布</option>
                        {!PUBLIC_SITE && <option value="archived">已归档知拾</option>}
                      </select>

                      <button
                        type="button"
                        onClick={() => void copyText("plain", `${editTitle}\n\n${toPlainPostText(editContent)}`)}
                        className="inline-flex items-center gap-1 rounded-lg bg-accent px-2.5 py-1.5 text-xs font-semibold text-white hover:opacity-90"
                        title="自动去除 Markdown 符号，适合直接粘贴发 X / 小红书 / 朋友圈"
                      >
                        {copiedKey === "plain" ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
                        {copiedKey === "plain" ? "已复制纯文本" : "复制纯文本发帖"}
                      </button>

                      <button
                        type="button"
                        onClick={() => void copyText("full", `# ${editTitle}\n\n${editContent}`)}
                        className="inline-flex items-center gap-1 rounded-lg border border-line bg-subtle px-2.5 py-1.5 text-xs font-medium text-ink hover:border-accent hover:text-accent-fg"
                      >
                        {copiedKey === "full" ? <Check className="h-3.5 w-3.5 text-emerald-600" /> : <Copy className="h-3.5 w-3.5" />}
                        {copiedKey === "full" ? "已复制 MD" : "复制 Markdown"}
                      </button>

                      <button
                        type="button"
                        disabled={savingPost}
                        onClick={() => void handleSavePost()}
                        className="inline-flex items-center gap-1 rounded-lg border border-line bg-surface px-2.5 py-1.5 text-xs font-medium text-ink-2 hover:text-ink"
                      >
                        <Save className="h-3.5 w-3.5" />
                        保存
                      </button>

                      {PUBLIC_SITE ? (
                        <button
                          type="button"
                          title="导出 Markdown"
                          onClick={() => {
                            const file = new Blob([`# ${editTitle}\n\n${editContent}`], { type: "text/markdown;charset=utf-8" });
                            const link = document.createElement("a");
                            link.href = URL.createObjectURL(file);
                            link.download = `aihot-${activePost.id}.md`;
                            link.click();
                            URL.revokeObjectURL(link.href);
                          }}
                          className="rounded-lg border border-line p-1.5 text-ink-3 hover:text-accent-fg"
                        >
                          <Download className="h-3.5 w-3.5" />
                        </button>
                      ) : (
                      <button
                        type="button"
                        disabled={archivingPost}
                        onClick={() => void handleArchivePostGlean()}
                        className="inline-flex items-center gap-1 rounded-lg border border-line bg-surface px-2.5 py-1.5 text-xs font-medium text-ink-2 hover:border-accent hover:text-accent-fg disabled:opacity-50"
                      >
                        <BookMarked className="h-3.5 w-3.5" />
                        {archivingPost ? "归档中..." : "归档知拾"}
                      </button>
                      )}

                      <button
                        type="button"
                        onClick={() => void handleDeletePost(activePost.id)}
                        className="rounded-lg border border-line p-1.5 text-ink-3 hover:border-rose-400 hover:text-rose-600"
                        title="删除稿件"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>

                  {/* Editable Title */}
                  <div>
                    <label className="text-[11px] font-semibold text-ink-3">主标题（点击下方备选钩子可一键替换）</label>
                    <input
                      type="text"
                      value={editTitle}
                      onChange={(e) => setEditTitle(e.target.value)}
                      className="font-editorial mt-1 w-full rounded-xl border border-line bg-subtle/50 px-3.5 py-2 text-lg font-bold text-ink focus:border-accent focus:bg-surface focus:outline-none"
                    />
                  </div>

                  {/* Alternative Hooks */}
                  {activePost.metadata_json?.hooks && activePost.metadata_json.hooks.length > 0 && (
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="text-[11px] font-semibold text-ink-3">备选标题：</span>
                      {activePost.metadata_json.hooks.map((h, i) => (
                        <button
                          key={i}
                          type="button"
                          onClick={() => setEditTitle(h)}
                          className="rounded-lg border border-line bg-subtle/80 px-2.5 py-1 text-[11px] text-ink-2 transition hover:border-accent hover:text-accent-fg"
                        >
                          {h}
                        </button>
                      ))}
                    </div>
                  )}

                  {/* Clean Preview / Edit Toggle */}
                  <div>
                    <div className="mb-2 flex items-center justify-between">
                      <span className="text-[11px] font-semibold text-ink-3">正文内容</span>
                      <div className="flex rounded-lg border border-line bg-subtle p-0.5 text-[11px]">
                        <button
                          type="button"
                          onClick={() => setEditorMode("preview")}
                          className={`rounded-md px-2.5 py-0.5 font-semibold transition ${
                            editorMode === "preview" ? "bg-surface text-accent-fg shadow-sm" : "text-ink-3 hover:text-ink"
                          }`}
                        >
                          成稿阅读预览
                        </button>
                        <button
                          type="button"
                          onClick={() => setEditorMode("edit")}
                          className={`rounded-md px-2.5 py-0.5 font-semibold transition ${
                            editorMode === "edit" ? "bg-surface text-accent-fg shadow-sm" : "text-ink-3 hover:text-ink"
                          }`}
                        >
                          编辑源码
                        </button>
                      </div>
                    </div>

                    {editorMode === "preview" ? (
                      <div className="reading-prose space-y-3 rounded-xl border border-line bg-subtle/25 p-5 text-ink">
                        {editContent.split(/\n{2,}/).map((block, idx) => {
                          const trimmed = block.trim();
                          if (!trimmed) return null;
                          if (trimmed.startsWith("### ")) {
                            return (
                              <h4 key={idx} className="pt-2 text-sm font-bold text-accent-fg">
                                {trimmed.replace(/^###\s+/, "")}
                              </h4>
                            );
                          }
                          if (trimmed.startsWith("## ")) {
                            return (
                              <h3 key={idx} className="font-editorial border-b border-line pb-1 pt-3 text-base font-bold text-ink">
                                {trimmed.replace(/^##\s+/, "")}
                              </h3>
                            );
                          }
                          if (trimmed.startsWith("- ") || trimmed.startsWith("* ")) {
                            const items = trimmed.split("\n").filter((l) => l.trim());
                            return (
                              <ul key={idx} className="list-disc space-y-1.5 pl-5 text-[14.5px] text-ink-2">
                                {items.map((li, j) => (
                                  <li key={j}>{li.replace(/^[-*]\s+/, "").replace(/\*\*(.+?)\*\*/g, "$1")}</li>
                                ))}
                              </ul>
                            );
                          }
                          return (
                            <p key={idx} className="whitespace-pre-line text-[15px] leading-relaxed text-ink">
                              {trimmed.replace(/\*\*(.+?)\*\*/g, "$1")}
                            </p>
                          );
                        })}
                      </div>
                    ) : (
                      <textarea
                        rows={18}
                        value={editContent}
                        onChange={(e) => setEditContent(e.target.value)}
                        className="reading-prose w-full rounded-xl border border-line bg-subtle/35 p-4 text-sm text-ink focus:border-accent focus:bg-surface focus:outline-none"
                      />
                    )}
                  </div>

                  {/* Hashtags + Cover Image Prompt */}
                  <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                    {activePost.metadata_json?.hashtags && activePost.metadata_json.hashtags.length > 0 && (
                      <div className="rounded-xl border border-line bg-subtle/50 p-3">
                        <div className="flex items-center justify-between text-[11px] font-bold text-ink-3">
                          <span>推荐话题标签</span>
                          <button
                            type="button"
                            onClick={() => void copyText("tags", (activePost.metadata_json.hashtags || []).join(" "))}
                            className="text-accent-fg hover:underline"
                          >
                            {copiedKey === "tags" ? "已复制" : "复制标签"}
                          </button>
                        </div>
                        <div className="mt-2 flex flex-wrap gap-1.5">
                          {activePost.metadata_json.hashtags.map((t, i) => (
                            <span key={i} className="rounded-md bg-surface px-2 py-0.5 text-xs font-medium text-accent-fg border border-line">
                              {t}
                            </span>
                          ))}
                        </div>
                      </div>
                    )}

                    {activePost.metadata_json?.cover_prompt && (
                      <div className="rounded-xl border border-line bg-subtle/50 p-3">
                        <div className="flex items-center justify-between text-[11px] font-bold text-ink-3">
                          <span>封面配图 Prompt（可直接用于生图）</span>
                          <button
                            type="button"
                            onClick={() => void copyText("cover", activePost.metadata_json.cover_prompt || "")}
                            className="text-accent-fg hover:underline"
                          >
                            {copiedKey === "cover" ? "已复制" : "复制 Prompt"}
                          </button>
                        </div>
                        <p className="mt-1.5 text-[11px] leading-relaxed text-ink-2">
                          {activePost.metadata_json.cover_prompt}
                        </p>
                      </div>
                    )}
                  </div>

                  {/* Source Event Backlinks */}
                  {activePost.source_event_ids_json.length > 0 && (
                    <div className="flex flex-wrap items-center gap-2 border-t border-line pt-3 text-[11px] text-ink-3">
                      <span>素材溯源：</span>
                      {activePost.source_event_ids_json.map((eid, idx) => (
                        <Link
                          key={eid}
                          href={`/events/${eid}`}
                          className="rounded-md border border-line bg-subtle px-2 py-0.5 font-medium text-ink-2 hover:text-accent-fg"
                        >
                          {activePost.metadata_json?.source_titles?.[idx] || `事件 #${idx + 1}`} →
                        </Link>
                      ))}
                    </div>
                  )}
                </div>
              ) : (
                <div className="flex min-h-[420px] flex-col items-center justify-center text-center">
                  <PenTool className="h-9 w-9 text-accent/60" />
                  <p className="font-editorial mt-3 text-lg font-bold text-ink">
                    选好左侧热点素材与写作 Skill，一键生成高质感帖子
                  </p>
                  <p className="mt-1 max-w-md text-xs leading-relaxed text-ink-3">
                    系统会自动把事件全文事实、量化硬指标、GitHub README 能力与多立场开发者热评打包喂给你的 Skill，告别空洞水文。
                  </p>
                </div>
              )}
            </section>
          </div>
        </div>
      ) : (
        /* ==================== TAB 2: CONFIGURABLE SKILLS CENTER ==================== */
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          {/* Left Skills Directory */}
          <section className="space-y-3 rounded-2xl border border-line bg-surface p-4 shadow-card lg:col-span-4">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-xs font-bold uppercase tracking-wider text-ink">
                全部写作 Skills ({skills.length})
              </h2>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  onClick={() => setShowImportModal(true)}
                  className="inline-flex items-center gap-1 rounded-lg border border-line bg-subtle px-2 py-1 text-[11px] font-medium text-ink hover:border-accent"
                >
                  <Upload className="h-3 w-3" />
                  导入 SKILL.md
                </button>
                <button
                  type="button"
                  onClick={() => loadSkillIntoEditor(null)}
                  className="inline-flex items-center gap-1 rounded-lg bg-accent px-2.5 py-1 text-[11px] font-semibold text-white hover:opacity-90"
                >
                  <Plus className="h-3 w-3" />
                  新建
                </button>
              </div>
            </div>

            <div className="space-y-2">
              {skills.map((s) => {
                const active = editingSkillId === s.id;
                const pm = PLATFORM_META[s.platform] || PLATFORM_META.custom;
                return (
                  <div
                    key={s.id}
                    onClick={() => loadSkillIntoEditor(s)}
                    role="button"
                    tabIndex={0}
                    onKeyDown={(e) => {
                      if (e.key === "Enter") loadSkillIntoEditor(s);
                    }}
                    className={`cursor-pointer rounded-xl border p-3 transition ${
                      active
                        ? "border-accent bg-accent-soft/65"
                        : "border-line bg-subtle/40 hover:border-line-strong"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-1.5">
                        <span className={`rounded border px-1.5 py-0.5 text-[10px] font-bold ${pm.badgeClass}`}>
                          {pm.label}
                        </span>
                        {s.is_builtin && (
                          <span className="rounded bg-surface px-1.5 py-0.5 text-[10px] text-ink-3 border border-line">
                            内置
                          </span>
                        )}
                      </div>
                      <label
                        className="inline-flex items-center gap-1 text-[10px] text-ink-3"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <input
                          type="checkbox"
                          checked={s.enabled}
                          onChange={() => void handleToggleSkillEnabled(s)}
                          className="accent-orange-600"
                        />
                        {s.enabled ? "启用" : "停用"}
                      </label>
                    </div>
                    <div className="mt-1.5 text-xs font-bold text-ink">{s.name}</div>
                    <p className="mt-0.5 line-clamp-2 text-[11px] text-ink-2">{s.description}</p>
                    <div className="font-mono-num mt-1.5 text-[10px] text-ink-3">
                      slug: {s.slug} · 已生成 {s.usage_count} 篇
                    </div>
                  </div>
                );
              })}
            </div>
          </section>

          {/* Right Skill Full Config Editor */}
          <section className="rounded-2xl border border-line bg-surface p-5 shadow-card lg:col-span-8 sm:p-6">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-3.5">
              <div>
                <h2 className="font-editorial text-lg font-bold text-ink">
                  {editingSkillId === "new" ? "新建自定义写作 Skill" : `编辑 Skill · ${skName}`}
                </h2>
                <p className="text-[11px] text-ink-3">
                  自定义 System Prompt、输出大纲、禁用词与示例参考，支持与外部 Agent 互通 SKILL.md 格式
                </p>
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                {currentEditingSkill && (
                  <>
                    <button
                      type="button"
                      onClick={() => void handleExportSkillMd(currentEditingSkill.id)}
                      className="inline-flex items-center gap-1 rounded-lg border border-line bg-subtle px-2.5 py-1.5 text-xs font-medium text-ink hover:border-line-strong"
                    >
                      <Download className="h-3.5 w-3.5" />
                      导出 SKILL.md
                    </button>
                    {currentEditingSkill.is_builtin ? (
                      <button
                        type="button"
                        onClick={() => void handleResetSkill(currentEditingSkill.id)}
                        className="inline-flex items-center gap-1 rounded-lg border border-line px-2.5 py-1.5 text-xs text-ink-2 hover:text-ink"
                      >
                        <RotateCcw className="h-3.5 w-3.5" />
                        恢复默认
                      </button>
                    ) : (
                      <button
                        type="button"
                        onClick={() => void handleDeleteSkill(currentEditingSkill.id)}
                        className="inline-flex items-center gap-1 rounded-lg border border-rose-500/30 px-2.5 py-1.5 text-xs text-rose-700 hover:bg-rose-500/10 dark:text-rose-300"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                        删除
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => {
                        setSelectedSkillId(currentEditingSkill.id);
                        setTab("compose");
                      }}
                      className="inline-flex items-center gap-1 rounded-lg border border-accent/35 bg-accent-soft px-2.5 py-1.5 text-xs font-semibold text-accent-fg"
                    >
                      去写帖 →
                    </button>
                  </>
                )}
              </div>
            </div>

            <div className="mt-4 space-y-4">
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <div className="sm:col-span-2">
                  <label className="block text-[11px] font-semibold text-ink-3">Skill 名称</label>
                  <input
                    type="text"
                    value={skName}
                    onChange={(e) => setSkName(e.target.value)}
                    placeholder="例如：我的个人技术博客风格 / 知乎硬核回答"
                    className="mt-1 w-full rounded-xl border border-line bg-subtle/70 px-3 py-2 text-xs text-ink focus:border-accent focus:bg-surface focus:outline-none"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-semibold text-ink-3">适配平台</label>
                  <select
                    value={skPlatform}
                    onChange={(e) => setSkPlatform(e.target.value)}
                    className="mt-1 w-full rounded-xl border border-line bg-subtle/70 px-3 py-2 text-xs text-ink focus:border-accent focus:outline-none"
                  >
                    {Object.entries(PLATFORM_META).map(([k, v]) => (
                      <option key={k} value={k}>
                        {v.label}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-ink-3">一句话定位描述</label>
                <input
                  type="text"
                  value={skDesc}
                  onChange={(e) => setSkDesc(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-line bg-subtle/70 px-3 py-2 text-xs text-ink focus:border-accent focus:bg-surface focus:outline-none"
                />
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
                <div>
                  <label className="block text-[11px] font-semibold text-ink-3">人设与语气</label>
                  <input
                    type="text"
                    value={skTone}
                    onChange={(e) => setSkTone(e.target.value)}
                    className="mt-1 w-full rounded-xl border border-line bg-subtle/70 px-3 py-2 text-xs text-ink focus:border-accent focus:bg-surface focus:outline-none"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-semibold text-ink-3">目标受众</label>
                  <input
                    type="text"
                    value={skAudience}
                    onChange={(e) => setSkAudience(e.target.value)}
                    className="mt-1 w-full rounded-xl border border-line bg-subtle/70 px-3 py-2 text-xs text-ink focus:border-accent focus:bg-surface focus:outline-none"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-semibold text-ink-3">建议篇幅（字数上限）</label>
                  <input
                    type="number"
                    min={200}
                    max={6000}
                    value={skMaxLen}
                    onChange={(e) => setSkMaxLen(Number(e.target.value) || 1500)}
                    className="font-mono-num mt-1 w-full rounded-xl border border-line bg-subtle/70 px-3 py-2 text-xs text-ink focus:border-accent focus:bg-surface focus:outline-none"
                  />
                </div>
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-ink-3">
                  核心 System Prompt 指令（决定文章灵魂、视角深度与写作约束）
                </label>
                <textarea
                  rows={6}
                  value={skPrompt}
                  onChange={(e) => setSkPrompt(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-line bg-subtle/70 p-3 font-mono text-xs leading-relaxed text-ink focus:border-accent focus:bg-surface focus:outline-none"
                />
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-ink-3">推荐输出结构大纲</label>
                <textarea
                  rows={5}
                  value={skStructure}
                  onChange={(e) => setSkStructure(e.target.value)}
                  className="mt-1 w-full rounded-xl border border-line bg-subtle/70 p-3 font-mono text-xs leading-relaxed text-ink focus:border-accent focus:bg-surface focus:outline-none"
                />
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                <div>
                  <label className="block text-[11px] font-semibold text-ink-3">禁用词 / 反标题党词库（逗号分隔）</label>
                  <input
                    type="text"
                    value={skBanned}
                    onChange={(e) => setSkBanned(e.target.value)}
                    placeholder="震惊, 炸了, 王炸, 史诗级"
                    className="mt-1 w-full rounded-xl border border-line bg-subtle/70 px-3 py-2 text-xs text-ink focus:border-accent focus:bg-surface focus:outline-none"
                  />
                </div>
                <div>
                  <label className="block text-[11px] font-semibold text-ink-3">固定推荐话题标签</label>
                  <input
                    type="text"
                    value={skHashtags}
                    onChange={(e) => setSkHashtags(e.target.value)}
                    placeholder="#AI, #LLM, #AIAgent"
                    className="mt-1 w-full rounded-xl border border-line bg-subtle/70 px-3 py-2 text-xs text-ink focus:border-accent focus:bg-surface focus:outline-none"
                  />
                </div>
              </div>

              <div>
                <label className="block text-[11px] font-semibold text-ink-3">风格参考示例 / Few-shot（可选）</label>
                <textarea
                  rows={3}
                  value={skExample}
                  onChange={(e) => setSkExample(e.target.value)}
                  placeholder="粘贴一段你最满意的过往爆款开头或风格范例，AI 会模仿你的表达节奏..."
                  className="mt-1 w-full rounded-xl border border-line bg-subtle/70 p-3 text-xs leading-relaxed text-ink focus:border-accent focus:bg-surface focus:outline-none"
                />
              </div>

              <div className="flex flex-wrap items-center gap-4 rounded-xl border border-line bg-subtle/50 px-3.5 py-2.5 text-xs text-ink-2">
                <label className="inline-flex cursor-pointer items-center gap-1.5">
                  <input
                    type="checkbox"
                    checked={skIncludeSources}
                    onChange={(e) => setSkIncludeSources(e.target.checked)}
                    className="accent-orange-600"
                  />
                  附带一手原文出处
                </label>
                <label className="inline-flex cursor-pointer items-center gap-1.5">
                  <input
                    type="checkbox"
                    checked={skIncludeOpinions}
                    onChange={(e) => setSkIncludeOpinions(e.target.checked)}
                    className="accent-orange-600"
                  />
                  融入社区正反热评
                </label>
                <label className="inline-flex cursor-pointer items-center gap-1.5">
                  <input
                    type="checkbox"
                    checked={skIncludeRepo}
                    onChange={(e) => setSkIncludeRepo(e.target.checked)}
                    className="accent-orange-600"
                  />
                  融入 GitHub 仓库指标与 README
                </label>
                <label className="ml-auto inline-flex cursor-pointer items-center gap-1.5 font-semibold text-ink">
                  <input
                    type="checkbox"
                    checked={skEnabled}
                    onChange={(e) => setSkEnabled(e.target.checked)}
                    className="accent-orange-600"
                  />
                  启用该 Skill
                </label>
              </div>

              <div className="flex justify-end">
                <button
                  type="button"
                  disabled={savingSkill}
                  onClick={() => void handleSaveSkill()}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-accent px-5 py-2.5 text-xs font-bold text-white shadow-sm transition hover:opacity-90 disabled:opacity-50"
                >
                  <Save className="h-3.5 w-3.5" />
                  {savingSkill ? "保存中..." : editingSkillId === "new" ? "创建并启用 Skill" : "保存 Skill 配置"}
                </button>
              </div>
            </div>
          </section>
        </div>
      )}

      {/* SKILL.md Import Modal */}
      {showImportModal && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 px-4 backdrop-blur-sm"
          onClick={() => setShowImportModal(false)}
        >
          <div
            className="w-full max-w-2xl rounded-2xl border border-line-strong bg-surface p-5 shadow-elevated sm:p-6"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between">
              <h3 className="font-editorial flex items-center gap-2 text-lg font-bold text-ink">
                <FilePlus2 className="h-5 w-5 text-accent" />
                通过标准 SKILL.md 导入写作技能
              </h3>
              <button
                type="button"
                onClick={() => setShowImportModal(false)}
                className="rounded-md p-1 text-ink-3 hover:text-ink"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <p className="mt-1 text-xs text-ink-2">
              完全兼容 Claude Code / Antigravity / OpenClaw 标准 <code className="rounded bg-subtle px-1 py-0.5 text-ink">SKILL.md</code>（支持多行 YAML Frontmatter + 完整章节保留 + 附带参考文档）。你可以直接选择本地文件，或粘贴全文：
            </p>
            <div className="mt-3 flex flex-wrap items-center gap-2 rounded-xl border border-dashed border-line-strong bg-subtle/50 px-3.5 py-2.5 text-xs">
              <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg bg-accent px-3 py-1.5 font-semibold text-white hover:opacity-90">
                <Upload className="h-3.5 w-3.5" />
                选择本地 SKILL.md 文件（可多选附带 references/*.md）
                <input
                  type="file"
                  accept=".md,.markdown,.txt"
                  multiple
                  className="hidden"
                  onChange={(e) => void handleSkillFileUpload(e.target.files)}
                />
              </label>
              {importRefs.length > 0 && (
                <span className="text-[11px] font-medium text-emerald-700 dark:text-emerald-300">
                  已附带 {importRefs.length} 个参考文档：{importRefs.map((r) => r.filename).join(", ")}
                </span>
              )}
            </div>
            <textarea
              rows={14}
              value={importMd}
              onChange={(e) => setImportMd(e.target.value)}
              className="mt-3 w-full rounded-xl border border-line bg-subtle/70 p-3 font-mono text-xs leading-relaxed text-ink focus:border-accent focus:bg-surface focus:outline-none"
            />
            <div className="mt-4 flex justify-end gap-2">
              <button
                type="button"
                onClick={() => setShowImportModal(false)}
                className="rounded-xl border border-line px-4 py-2 text-xs text-ink-2 hover:text-ink"
              >
                取消
              </button>
              <button
                type="button"
                disabled={savingSkill}
                onClick={() => void handleImportSkillMd()}
                className="rounded-xl bg-accent px-4 py-2 text-xs font-bold text-white hover:opacity-90 disabled:opacity-50"
              >
                {savingSkill ? "解析导入中..." : "立即解析并导入 Skill"}
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
