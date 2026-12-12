"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { PageLink as Link } from "@/components/PageNavigation";
import {
  BookMarked,
  Check,
  Copy,
  Download,
  FilePlus2,
  FileText,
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
import { usePersonalAI } from "@/components/PersonalAI";
import { WritingPreview } from "@/components/WritingPreview";
import { apiFetch, PUBLIC_SITE, formatRelativeTime } from "@/lib/api";
import type { AiSettings, ContentSkill, EventCard, GeneratedPost } from "@/lib/types";

const LOCAL_POSTS = "aihot.posts.v1";
const RECOVERY = "aihot.posts.recovery.v1";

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
  const [showEditor, setShowEditor] = useState(false);
  const [selectedOnly, setSelectedOnly] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const localVersion = useRef<string | null>(null);
  const personalAI = usePersonalAI();
  const [polishing, setPolishing] = useState<AbortController | null>(null);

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
  const unsavedEdits = !!activePost && (activePost.title !== editTitle || activePost.content_md !== editContent || activePost.status !== editStatus);
  const busy = generating || savingPost || archivingPost || deleting;

  // Ignore late replies if the visitor edits, switches or deletes the source draft.
  useEffect(() => () => polishing?.abort(), [polishing, activePost, editTitle, editContent]);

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
    return mergedEvents.filter(e =>
      (!selectedOnly || selectedEventIds.includes(e.id)) &&
      (!q || (e.title_zh || "").toLowerCase().includes(q) || e.title.toLowerCase().includes(q) ||
        (e.entities_json || []).some(ent => ent.toLowerCase().includes(q)))
    );
  }, [mergedEvents, eventFilter, selectedEventIds, selectedOnly]);

  function loadPostIntoEditor(p: GeneratedPost) {
    setActivePost(p);
    setEditTitle(p.title);
    setEditContent(p.content_md);
    setEditStatus(p.status);
    setCopiedKey(null);
  }

  function canReplaceDraft() {
    return !busy && (!unsavedEdits || confirm("当前修改尚未保存，确定放弃这些修改？"));
  }

  useEffect(() => {
    if (!PUBLIC_SITE) return;
    try {
      const raw = localStorage.getItem(LOCAL_POSTS);
      const stored = JSON.parse(raw || "[]");
      if (!Array.isArray(stored)) throw new Error();
      const local = stored.filter((p) => p?.id && typeof p.title === "string" && typeof p.content_md === "string" && Array.isArray(p.source_event_ids_json));
      if (local.length === stored.length) localVersion.current = raw;
      setPosts(local);
      if (!local.length) return;
      loadPostIntoEditor(local[0]);
      setShowEditor(!preselectedEvent);
      const recovery = JSON.parse(sessionStorage.getItem(RECOVERY) || "null");
      const original = local.find(p => p.id === recovery?.id && p.updated_at === recovery.updatedAt);
      if (original && typeof recovery.title === "string" && typeof recovery.content === "string") {
        loadPostIntoEditor(original);
        setEditTitle(recovery.title);
        setEditContent(recovery.content);
        setEditorMode("edit");
        setNotice({ type: "ok", text: "已恢复上次未保存的修改。" });
      }
    } catch {
      setNotice({ type: "err", text: "无法读取此浏览器中的稿件。" });
    }
  }, []);

  useEffect(() => {
    if (!activePost) return;
    if (PUBLIC_SITE) {
      try {
        if (unsavedEdits) {
          sessionStorage.setItem(RECOVERY, JSON.stringify({
            id: activePost.id, updatedAt: activePost.updated_at, title: editTitle, content: editContent,
          }));
        } else sessionStorage.removeItem(RECOVERY);
      } catch {
        if (unsavedEdits) setNotice({ type: "err", text: "浏览器无法暂存修改，请及时保存或下载。" });
      }
    }
    if (!unsavedEdits) return;
    function warn(e: BeforeUnloadEvent) { e.preventDefault(); e.returnValue = true; }
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [activePost, editTitle, editContent, unsavedEdits]);

  function saveLocalPosts(next: GeneratedPost[]) {
    try {
      if (localStorage.getItem(LOCAL_POSTS) !== localVersion.current) {
        setNotice({ type: "err", text: "本机稿件已在其他页面更新或无法读取，请先导出当前稿件再刷新。" });
        return false;
      }
      const raw = JSON.stringify(next);
      localStorage.setItem(LOCAL_POSTS, raw);
      localVersion.current = raw;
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
      prev.includes(id) ? prev.filter((x) => x !== id) : prev.length < 6 ? [...prev, id] : prev
    );
  }

  async function handleGenerate() {
    if (!skills.some(s => s.enabled && s.id === selectedSkillId)) {
      setNotice({ type: "err", text: "请先选择一个写作 Skill。" });
      return;
    }
    if (selectedEventIds.length === 0 && !customTopic.trim()) {
      setNotice({ type: "err", text: "请至少勾选 1 条热点素材，或在下方输入自定义选题。" });
      return;
    }
    if (!canReplaceDraft()) return;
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
      setEditorMode("preview");
      setShowEditor(true);
      window.scrollTo({ top: 0 });
      if (PUBLIC_SITE) {
        if (saveLocalPosts([created, ...posts])) setNotice({ type: "ok", text: "草稿已保存在此浏览器。" });
        return;
      }
      setPosts((prev) => [created, ...prev]);
      setSkills((prev) =>
        prev.map((s) => (s.id === created.skill_id ? { ...s, usage_count: s.usage_count + 1 } : s))
      );
      setNotice({ type: "ok", text: `已使用「${created.skill_name}」生成草稿。` });
    } catch {
      setNotice({ type: "err", text: "请求失败，无法连接后端服务。" });
    } finally {
      setGenerating(false);
    }
  }

  async function handlePolish() {
    if (!PUBLIC_SITE || !personalAI.configured || !activePost || !editContent.trim() || unsavedEdits || generating || polishing) return;
    const controller = new AbortController();
    setPolishing(controller);
    setNotice(null);
    try {
      const content = await personalAI.generate(
        "请润色这篇中文稿件的正文，使表达准确、自然、紧凑。保留原有风格、段落结构、事实、数字和来源链接，不添加未经证实的内容。仅返回 Markdown 正文，不重复主标题，不附说明或代码围栏。",
        JSON.stringify({ title: editTitle, content: editContent }),
        controller.signal
      );
      if (controller.signal.aborted) return;
      const now = new Date().toISOString();
      const polished: GeneratedPost = {
        ...activePost,
        id: `personal-${Date.now()}`,
        content_md: content,
        metadata_json: {
          ...activePost.metadata_json,
          ai_enhanced: true,
          model_used: personalAI.model,
          word_count: content.length,
        },
        status: "draft",
        created_at: now,
        updated_at: now,
      };
      loadPostIntoEditor(polished);
      setEditorMode("preview");
      if (saveLocalPosts([polished, ...posts])) {
        setNotice({ type: "ok", text: "润色稿已另存为此浏览器中的新草稿，原稿保留。" });
      }
    } catch (error) {
      if (!controller.signal.aborted) {
        setNotice({ type: "err", text: error instanceof Error ? error.message : "个人 AI 润色失败，请稍后重试。" });
      }
    } finally {
      setPolishing(null);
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
      if (!res.ok) throw new Error();
      const updated: GeneratedPost = await res.json();
      setPosts((prev) => prev.map((p) => (p.id === updated.id ? updated : p)));
      loadPostIntoEditor(updated);
      setNotice({ type: "ok", text: "稿件修改已保存。" });
    } catch {
      setNotice({ type: "err", text: "保存失败，当前修改已保留，请重试。" });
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
      setDeleting(true);
      try {
        const res = await apiFetch(`/api/studio/posts/${id}`, { method: "DELETE" });
        if (!res.ok) throw new Error();
        setPosts(next);
      } catch {
        setNotice({ type: "err", text: "删除失败，请重试。" });
        return;
      } finally {
        setDeleting(false);
      }
    }
    if (activePost?.id === id) {
      if (next[0]) loadPostIntoEditor(next[0]);
      else {
        setActivePost(null);
        setEditTitle("");
        setEditContent("");
        setShowEditor(false);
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
      setActivePost({ ...activePost, status: "archived" });
      setPosts((prev) => prev.map((p) => (p.id === activePost.id ? { ...p, status: "archived" } : p)));
      setNotice({ type: "ok", text: `稿件已同步归档至知拾文档库（documentId: ${data.archive?.document_id}）。` });
    } catch {
      setNotice({ type: "err", text: "归档失败，请重试。" });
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
    try {
      await navigator.clipboard.writeText(text);
      setCopiedKey(key);
      setTimeout(() => setCopiedKey(null), 1600);
    } catch {
      setNotice({ type: "err", text: "无法访问剪贴板，请手动复制。" });
    }
  }

  const currentEditingSkill = editingSkillId === "new" ? null : skills.find((s) => s.id === editingSkillId) || null;
  const enabledSkills = skills.filter((s) => s.enabled);

  const skill = enabledSkills.find(s => s.id === selectedSkillId);
  const picked = selectedEventIds.map(id => mergedEvents.find(e => e.id === id)).filter((e): e is EventCard => !!e);
  const canGenerate = !!skill && (picked.length > 0 || !!customTopic.trim()) && !busy && !polishing;

  function createBlank() {
    if (!canReplaceDraft() || !PUBLIC_SITE) return;
    const now = new Date().toISOString();
    const draft: GeneratedPost = {
      id: `draft-${Date.now()}`, created_at: now, updated_at: now,
      title: "", content_md: "", skill_id: null, skill_name: "自由写作", platform: "custom",
      source_event_ids_json: [], metadata_json: {}, status: "draft", extra_instruction: "",
    };
    if (!saveLocalPosts([draft, ...posts])) return;
    loadPostIntoEditor(draft);
    setEditorMode("edit");
    setShowEditor(true);
    setNotice(null);
  }

  return (
    <div className="space-y-5">
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-line pb-5">
        <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
          <h1 className="text-2xl font-bold text-ink">发帖工坊</h1>
          <span className="text-xs text-ink-3">
            {PUBLIC_SITE ? "稿件仅保存在此浏览器" : aiReady ? `AI 已就绪 · ${aiSettings?.model}` : "模板模式"}
          </span>
        </div>
        {PUBLIC_SITE ? (
          <div className="flex items-center gap-5">
            <Link href="/settings" className="inline-flex items-center gap-1.5 text-xs font-medium text-accent-fg hover:underline">
              <Sparkles size={15} />{personalAI.configured ? "个人 AI 设置" : "配置个人 AI"}
            </Link>
            <button type="button" onClick={createBlank} disabled={busy || !!polishing}
              className="inline-flex h-9 items-center gap-2 rounded-lg border border-line px-3 text-[13px] font-medium text-ink-2 hover:bg-subtle disabled:opacity-50">
              <FilePlus2 size={16} /> 新建空白稿
            </button>
          </div>
        ) : (
          <div className="flex rounded-lg border border-line bg-subtle p-0.5 text-xs">
            <button type="button" onClick={() => setTab("compose")} aria-pressed={tab === "compose"}
              className={`inline-flex h-[30px] items-center gap-1.5 rounded-md px-3 font-medium ${tab === "compose" ? "bg-surface text-accent-fg shadow-sm" : "text-ink-2"}`}>
              <Wand2 size={15} />稿件创作
            </button>
            <button type="button" onClick={() => setTab("skills")} aria-pressed={tab === "skills"}
              className={`inline-flex h-[30px] items-center gap-1.5 rounded-md px-3 font-medium ${tab === "skills" ? "bg-surface text-accent-fg shadow-sm" : "text-ink-2"}`}>
              <SlidersHorizontal size={15} />写作技能 ({skills.length})
            </button>
          </div>
        )}
      </header>
      {notice && (
        <div role="status" className={`flex items-center justify-between gap-3 rounded-lg px-3 py-2 text-[13px] ${notice.type === "ok" ? "bg-accent-soft text-accent-fg" : "bg-rose-500/10 text-rose-700 dark:text-rose-300"}`}>
          <span className="break-words">{notice.text}</span>
          <button type="button" aria-label="关闭通知" onClick={() => setNotice(null)}><X size={16} /></button>
        </div>
      )}
      {PUBLIC_SITE || tab === "compose" ? (
        <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-[minmax(340px,35%)_minmax(0,1fr)] lg:gap-8 xl:gap-10">
          <div className="flex rounded-lg border border-line bg-subtle p-0.5 text-[13px] font-medium lg:hidden">
            <button type="button" aria-pressed={!showEditor} onClick={() => setShowEditor(false)}
              className={`h-9 flex-1 rounded-md ${!showEditor ? "bg-surface text-accent-fg shadow-sm" : "text-ink-2"}`}>选材与模板</button>
            <button type="button" aria-pressed={showEditor} onClick={() => setShowEditor(true)}
              className={`h-9 flex-1 rounded-md ${showEditor ? "bg-surface text-accent-fg shadow-sm" : "text-ink-2"}`}>
              {activePost ? `我的稿件 · ${posts.length}` : "选题预览"}
            </button>
          </div>
          <fieldset disabled={generating} className={`min-w-0 space-y-4 lg:block lg:border-r lg:border-line lg:pr-7 ${showEditor ? "hidden" : ""}`}>
            <div className="flex items-center justify-between gap-3">
              <h2 className="text-base font-semibold text-ink">情报素材</h2>
              <div className="flex items-center gap-3 text-xs">
                <button type="button" onClick={() => { setSelectedOnly(!selectedOnly); setEventFilter(""); }} aria-pressed={selectedOnly}
                  className={`rounded-md px-2 py-1.5 tabular-nums ${selectedOnly ? "bg-accent-soft text-accent-fg" : "text-ink-2 hover:bg-subtle"}`}>
                  {selectedOnly ? "返回全部" : `已选 ${selectedEventIds.length} / 6`}
                </button>
                <button type="button" disabled={!selectedEventIds.length} onClick={() => { setSelectedEventIds([]); setSelectedOnly(false); }}
                  className="text-ink-3 hover:text-accent-fg disabled:opacity-40">清空</button>
              </div>
            </div>
            <div>
              <div className="relative">
                <Search size={16} className="absolute left-3 top-2.5 text-ink-3" />
                <input type="search" value={eventFilter} onChange={e => setEventFilter(e.target.value)}
                  aria-label="搜索素材" placeholder="搜索标题、项目或模型" className="h-9 w-full rounded-lg border border-line bg-surface pl-9 pr-3 text-[13px] text-ink placeholder:text-ink-3" />
              </div>
              <div className="mt-2 h-[224px] overflow-y-auto" aria-label="情报列表">
                {filteredEvents.map(ev => {
                  const checked = selectedEventIds.includes(ev.id);
                  const limited = !checked && selectedEventIds.length >= 6;
                  return (
                    <label key={ev.id} title={limited ? "最多选择 6 条素材" : ev.title_zh || ev.title}
                      className={`flex h-14 items-start gap-2.5 rounded-md px-2.5 py-2 ${checked ? "bg-accent-soft" : "hover:bg-subtle"} ${limited ? "cursor-not-allowed opacity-50" : "cursor-pointer"}`}>
                      <input type="checkbox" disabled={limited} checked={checked} onChange={() => toggleEventPick(ev.id)}
                        className="mt-0.5 h-4 w-4 shrink-0 accent-accent" />
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-[13px] font-medium text-ink">{ev.title_zh || ev.title}</span>
                        <span className="mt-1 block truncate text-xs text-ink-3">{ev.source_names?.[0] || "AI HOT"} · 热度 {Math.round(ev.heat_score)}</span>
                      </span>
                    </label>
                  );
                })}
                {!filteredEvents.length && <p className="py-10 text-center text-[13px] text-ink-3">{eventFilter ? "没有匹配的素材" : selectedOnly ? "尚未选择素材" : "暂无可用素材"}</p>}
              </div>
            </div>
            <label className="block border-t border-line pt-4 text-[13px] font-medium text-ink">
              主题与笔记
              <textarea rows={2} value={customTopic} onChange={e => setCustomTopic(e.target.value)} placeholder="自定义选题，或补充一段资料…"
                className="mt-2 block w-full rounded-lg border border-line bg-surface px-3 py-2 text-[13px] font-normal text-ink placeholder:text-ink-3" />
            </label>
            <div>
              <div className="flex items-center justify-between">
                <label htmlFor="writing-skill" className="text-[13px] font-medium text-ink">写作模板</label>
                {!PUBLIC_SITE && (
                  <button type="button" onClick={() => { loadSkillIntoEditor(skill || null); setTab("skills"); }}
                    className="text-xs text-accent-fg hover:underline">配置技能</button>
                )}
              </div>
              <select id="writing-skill" value={skill?.id || ""} onChange={e => setSelectedSkillId(e.target.value)}
                className="mt-2 h-9 w-full truncate rounded-lg border border-line bg-surface px-2 text-[13px] text-ink">
                {!skill && <option disabled value="">{enabledSkills.length ? "选择写作模板" : "暂无可用模板"}</option>}
                {enabledSkills.map(s => <option key={s.id} value={s.id}>{s.name}</option>)}
              </select>
              {skill && <p className="mt-1.5 text-xs leading-5 text-ink-3">{skill.description}</p>}
            </div>
            <label className="block text-[13px] font-medium text-ink">
              写作要求
              <textarea rows={2} value={extraInstruction} onChange={e => setExtraInstruction(e.target.value)} placeholder="例如：重点对比部署成本和开源许可"
                className="mt-2 block w-full rounded-lg border border-line bg-surface px-3 py-2 text-[13px] font-normal text-ink placeholder:text-ink-3" />
            </label>
            <button type="button" disabled={!canGenerate} onClick={handleGenerate}
              className="inline-flex h-10 w-full items-center justify-center gap-2 rounded-lg bg-accent text-sm font-semibold text-white shadow-action hover:opacity-90 disabled:opacity-50">
              <Wand2 size={16} />{generating ? "生成中…" : "生成草稿"}
            </button>
          </fieldset>
          <section aria-label="稿件工作区" className={`min-w-0 space-y-4 lg:block ${showEditor ? "" : "hidden"}`}>
            {activePost ? (
              <>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex min-w-0 flex-1 basis-60 items-center gap-3">
                    <h2 className="shrink-0 text-base font-semibold text-ink">我的稿件</h2>
                    <select aria-label="历史稿件" disabled={busy || !!polishing} value={activePost.id}
                      className="h-9 min-w-0 flex-1 truncate rounded-lg border border-line bg-surface px-2 text-[13px] text-ink"
                      onChange={e => {
                        const next = posts.find(p => p.id === e.target.value);
                        if (next && canReplaceDraft()) {
                          loadPostIntoEditor(next);
                          setEditorMode("preview");
                          setNotice(null);
                        }
                      }}>
                      {!posts.some(p => p.id === activePost.id) && <option value={activePost.id}>未保存 · {editTitle}</option>}
                      {posts.map(p => (
                        <option key={p.id} value={p.id}>{p.metadata_json?.ai_enhanced ? "AI · " : ""}{p.title || "无标题"} · {STATUS_LABELS[p.status] || p.status} · {formatRelativeTime(p.updated_at)}</option>
                      ))}
                    </select>
                  </div>
                  <div className="flex items-center gap-1">
                    <select aria-label="稿件状态" disabled={busy || !!polishing} value={editStatus}
                      onChange={e => { setEditStatus(e.target.value); void handleSavePost(e.target.value); }}
                      className="h-9 rounded-lg border border-line bg-surface px-2 text-xs text-ink">
                      <option value="draft">草稿</option>
                      <option value="ready">待发布</option>
                      <option value="published">已发布</option>
                      {!PUBLIC_SITE && <option value="archived">已归档知拾</option>}
                    </select>
                    <button type="button" title="复制纯文本" aria-label="复制纯文本" className="tool-button"
                      onClick={() => void copyText("plain", `${editTitle}\n\n${toPlainPostText(editContent)}`)}>
                      {copiedKey === "plain" ? <Check size={17} className="text-emerald-600" /> : <Copy size={17} />}
                    </button>
                    <button type="button" title="复制 Markdown" aria-label="复制 Markdown" className="tool-button"
                      onClick={() => void copyText("full", `# ${editTitle}\n\n${editContent}`)}>
                      {copiedKey === "full" ? <Check size={17} className="text-emerald-600" /> : <FileText size={17} />}
                    </button>
                    <button type="button" title="下载 Markdown" aria-label="下载 Markdown" className="tool-button"
                      onClick={() => {
                        const file = new Blob([`# ${editTitle}\n\n${editContent}`], { type: "text/markdown;charset=utf-8" });
                        const link = document.createElement("a");
                        link.href = URL.createObjectURL(file);
                        link.download = `aihot-${activePost.id}.md`;
                        link.click();
                        URL.revokeObjectURL(link.href);
                      }}><Download size={17} /></button>
                    {!PUBLIC_SITE && (
                      <button type="button" className="tool-button disabled:opacity-50" disabled={busy || unsavedEdits} onClick={handleArchivePostGlean}
                        title={unsavedEdits ? "请先保存修改" : "归档到知拾"} aria-label="归档到知拾">
                        <BookMarked size={17} />
                      </button>
                    )}
                    <button type="button" onClick={() => void handleDeletePost(activePost.id)} disabled={busy || !!polishing}
                      className="tool-button hover:text-rose-600 disabled:opacity-50" title="删除稿件" aria-label="删除稿件">
                      <Trash2 size={16} />
                    </button>
                  </div>
                </div>
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line pb-4">
                  <div className="flex flex-wrap items-center gap-2 text-xs text-ink-3">
                    <span className="text-ink-2">{activePost.skill_name}</span>
                    <span>· {editContent.length} 字</span>
                    {activePost.metadata_json?.ai_enhanced && <span className="break-all">· {activePost.metadata_json.model_used || "AI"}</span>}
                    {unsavedEdits && <span className="text-amber-700 dark:text-amber-300">未保存</span>}
                  </div>
                  <div className="flex items-center gap-3">
                    <div className="flex rounded-lg border border-line bg-subtle p-0.5 text-xs font-medium">
                      {(["preview", "edit"] as const).map(mode => (
                        <button key={mode} type="button" onClick={() => setEditorMode(mode)} aria-pressed={editorMode === mode}
                          className={`h-7 rounded-md px-3 ${editorMode === mode ? "bg-surface text-accent-fg shadow-sm" : "text-ink-2"}`}>
                          {mode === "preview" ? "预览" : "编辑"}
                        </button>
                      ))}
                    </div>
                    <button type="button" disabled={busy || !!polishing} onClick={() => void handleSavePost()}
                      className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-accent px-3 text-xs font-medium text-white hover:opacity-90 disabled:opacity-50">
                      <Save size={15} />{savingPost ? "保存中…" : "保存"}
                    </button>
                  </div>
                </div>
                {PUBLIC_SITE && personalAI.configured && (
                  <div className="flex flex-wrap items-center gap-3 text-xs">
                    <button type="button" disabled={!polishing && (busy || !editContent.trim() || unsavedEdits)}
                      onClick={() => polishing ? polishing.abort() : void handlePolish()}
                      className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-accent-soft px-3 font-semibold text-accent-fg disabled:opacity-50">
                      {polishing ? <><X size={15} />取消润色</> : <><Wand2 size={15} />个人 AI 润色</>}
                    </button>
                    <span className="min-w-0 flex-1 basis-48 break-words leading-5 text-ink-3" role="status">
                      {unsavedEdits ? "请先保存对原稿的修改。" : polishing ? "正在润色正文…" : `将标题和正文发送给 ${personalAI.model}，可能产生费用。结果另存为本机草稿。`}
                    </span>
                  </div>
                )}
                {editorMode === "preview" ? (
                  <>
                    <h2 className="break-words text-xl font-bold leading-8 text-ink">{editTitle || "无标题"}</h2>
                    {editContent ? <WritingPreview content={editContent} /> : <p className="text-sm text-ink-3">正文为空</p>}
                  </>
                ) : (
                  <fieldset className="min-w-0 space-y-3" disabled={busy || !!polishing}>
                    <input type="text" aria-label="稿件标题" value={editTitle} onChange={e => setEditTitle(e.target.value)}
                      placeholder="标题" className="h-12 w-full rounded-lg border border-line bg-surface px-3 text-lg font-bold text-ink" />
                    {!!activePost.metadata_json?.hooks?.length && (
                      <details className="text-xs text-ink-2">
                        <summary className="cursor-pointer text-accent-fg">备选标题 · {activePost.metadata_json.hooks.length}</summary>
                        {activePost.metadata_json.hooks.map((h, i) => (
                          <button key={i} type="button" onClick={() => setEditTitle(h)} className="mt-1 block w-full break-words rounded-md py-1.5 text-left hover:text-accent-fg">{h}</button>
                        ))}
                      </details>
                    )}
                    <textarea rows={18} aria-label="稿件正文" value={editContent} onChange={e => setEditContent(e.target.value)}
                      placeholder="正文" className="w-full rounded-lg border border-line bg-surface p-4 text-[15px] leading-7 text-ink" />
                  </fieldset>
                )}
                {!!activePost.metadata_json?.hashtags?.length && (
                  <div className="flex flex-wrap items-center gap-2 border-t border-line pt-4 text-[13px] text-accent-fg">
                    <button type="button" className="tool-button" aria-label="复制标签" title="复制标签"
                      onClick={() => void copyText("tags", (activePost.metadata_json.hashtags || []).join(" "))}>
                      {copiedKey === "tags" ? <Check size={16} /> : <Copy size={16} />}
                    </button>
                    <span className="break-words">{activePost.metadata_json.hashtags.join(" ")}</span>
                  </div>
                )}
                {activePost.metadata_json?.cover_prompt && (
                  <details className="border-t border-line pt-4 text-[13px] text-ink-2">
                    <summary className="cursor-pointer font-medium">封面配图提示词</summary>
                    <p className="mt-2 break-words leading-6">{activePost.metadata_json.cover_prompt}</p>
                    <button type="button" className="mt-2 text-xs text-accent-fg"
                      onClick={() => void copyText("cover", activePost.metadata_json.cover_prompt || "")}>
                      {copiedKey === "cover" ? "已复制" : "复制提示词"}
                    </button>
                  </details>
                )}
                {activePost.source_event_ids_json.length > 0 && (
                  <section className="space-y-2 border-t border-line pt-4 text-[13px]">
                    <h3 className="font-semibold text-ink">素材来源</h3>
                    {activePost.source_event_ids_json.map((id, i) => (
                      <Link key={id} href={`/events/${encodeURIComponent(id)}`} className="block break-words text-accent-fg hover:underline">
                        {activePost.metadata_json?.source_titles?.[i] || `事件 #${i + 1}`}
                      </Link>
                    ))}
                  </section>
                )}
              </>
            ) : (
              <>
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <h2 className="text-base font-semibold text-ink">选题预览</h2>
                  {skill && <span className="text-xs text-ink-3">{skill.name}</span>}
                </div>
                {picked.map(ev => (
                  <article key={ev.id} className="space-y-3 border-t border-line pt-5">
                    <div className="flex items-center justify-between gap-2 text-xs text-ink-3">
                      <span className="truncate">{ev.source_names?.[0] || "AI HOT"} · 热度 {Math.round(ev.heat_score)}</span>
                      <button type="button" aria-label={`移除素材 ${ev.title_zh || ev.title}`} title="移除素材" disabled={generating}
                        onClick={() => toggleEventPick(ev.id)} className="shrink-0 rounded-md p-1 hover:bg-subtle"><X size={16} /></button>
                    </div>
                    <h3 className="text-lg font-semibold leading-8 text-ink">
                      <Link href={`/events/${ev.id}`} className="hover:text-accent-fg">{ev.title_zh || ev.title}</Link>
                    </h3>
                    <p className="text-[15px] leading-7 text-ink-2">{ev.summary_zh || ev.summary}</p>
                    <div className="flex flex-wrap gap-3 text-xs text-accent-fg">
                      {ev.entities_json?.map(ent => (
                        <Link key={ent} href={`/entities/${encodeURIComponent(ent)}`} className="break-words hover:underline">{ent}</Link>
                      ))}
                    </div>
                  </article>
                ))}
                {customTopic.trim() && <p className="whitespace-pre-wrap border-t border-line pt-4 text-[15px] leading-7 text-ink">{customTopic}</p>}
                {!picked.length && !customTopic.trim() && <p className="py-12 text-center text-sm text-ink-3">尚未选择素材或填写主题</p>}
                {extraInstruction.trim() && <p className="whitespace-pre-wrap border-l-2 border-accent/40 pl-3 text-sm text-ink-2">{extraInstruction}</p>}
              </>
            )}
          </section>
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
