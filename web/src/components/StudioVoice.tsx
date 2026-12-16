"use client";

import { useEffect, useRef, useState } from "react";
import { Check, Fingerprint, Trash2 } from "lucide-react";
import { fromMarkdown } from "mdast-util-from-markdown";
import type { Nodes } from "mdast";
import type { GeneratedPost } from "@/lib/types";

const LIMIT = 600;
const storageKey = process.env.NEXT_PUBLIC_ADMIN_MODE === "true" ? "aihot.studio.voice.admin.v1" : "aihot.studio.voice.public.v1";
type Preference = { profile: string; enabled: boolean };

export function readVoice(raw: string | null): Preference | null {
  if (!raw) return null;
  try {
    const item = JSON.parse(raw);
    if (typeof item?.profile === "string" && item.profile.trim() && item.profile.length <= LIMIT && typeof item.enabled === "boolean") {
      return { profile: item.profile.trim(), enabled: item.enabled };
    }
  } catch { /* Ignore damaged local records. */ }
  return null;
}

// Discard quoted authors, instructions inside code, media and destinations before measuring prose.
function prose(node: Nodes): string {
  if (node.type === "text") return node.value;
  if (node.type === "blockquote" || node.type === "heading") return "";
  return "children" in node ? node.children.map(prose).join(node.type === "paragraph" ? "" : "\n") : "";
}

function measure(sample: string) {
  const tree = fromMarkdown(sample);
  const paragraphs = prose(tree).replace(/https?:\/\/[^\s。！？]+/gi, "").split(/\n+/).map(p => p.trim()).filter(Boolean);
  const text = paragraphs.join("\n");
  if (!/\p{L}/u.test(text)) return null;
  const sentences = text.split(/[。！？!?]+|\.(?=\s|$)|\n/).map(s => s.replace(/[^\p{L}\p{N}]/gu, "").length).filter(Boolean);
  const lengths = sentences.sort((a, b) => a - b);
  const first = paragraphs[0];
  return {
    length: lengths[Math.floor(lengths.length / 2)],
    perParagraph: sentences.length / paragraphs.length,
    headings: tree.children.some(n => n.type === "heading" && n.depth > 1),
    list: tree.children.some(n => n.type === "list"),
    question: /^[^。！？!?]*[？?]/.test(first),
    reader: /(?:你|您|大家|\byou\b)/i.test(text),
    comparison: /(?:相比|相较|比起|与其|对比|相反|前者|后者|\bcompared\b)/i.test(text),
    conditions: /(?:如果|只有|除非|前提|取决于|适用|限制|尚未|\bunless\b)/i.test(text),
    steps: /(?:首先|先.{1,30}再|接着|最后一步|第一步)/.test(text),
    exclamation: /[！!]/.test(text),
    endingQuestion: /[？?][”"'」』]?$/.test(text),
  };
}

// Each article has one vote. Every generated sentence comes from a closed set of style directions.
export function extractVoice(samples: string[]) {
  const articles = samples.map(measure).filter(a => a !== null);
  const count = articles.length;
  if (!count) return { profile: "", count };
  const common = (rule: (a: typeof articles[number]) => boolean) => articles.filter(rule).length > count / 2;
  const profile = [
    common(a => a.question) ? "用读者关心的具体问题开篇，尽快回答。" : "开篇直接交代要点。",
    common(a => a.length <= 16) ? "多用短句，重点单独成句。" : common(a => a.length >= 35)
      ? "用完整的长句展开因果和条件，关键处用短句停顿。" : "长短句交替，短句突出重点。",
    common(a => a.perParagraph <= 1.5) ? "一段说清一件事，换意就另起一段。" : "把观点和支撑细节写在同一段里。",
    common(a => a.reader) && "用第二人称和读者直接交流。",
    common(a => a.comparison) && "把差别放在同一条件下对照着讲。",
    common(a => a.steps) && "按实际操作先后展开，步骤之间自然衔接。",
    common(a => a.conditions) && "给出判断时说清前提和适用范围。",
    common(a => a.headings) && "较长的内容用具体的小标题分节。",
    common(a => a.list) && "同类要点用清单并列，每项简短。",
    common(a => !a.exclamation) && "语气克制，少用感叹号。",
    common(a => a.endingQuestion) && "结尾留下一个具体、值得讨论的问题。",
  ].filter(Boolean).join("");
  return { profile, count };
}

type Props = { posts: GeneratedPost[]; value: string; onChange: (profile: string) => void; disabled: boolean };

const field = "block w-full resize-y rounded-lg border border-line-strong bg-surface px-3 py-2 text-sm leading-6 text-ink placeholder:text-ink-3 focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent-soft";
const button = "inline-flex min-h-9 items-center justify-center gap-1.5 rounded-lg px-3 text-[13px] font-medium disabled:opacity-50";

export function StudioVoice({ posts, value, onChange, disabled }: Props) {
  const [saved, setSaved] = useState(value);
  const [draft, setDraft] = useState(value);
  const [ids, setIds] = useState<string[]>([]);
  const [pasted, setPasted] = useState("");
  const [mode, setMode] = useState<"posts" | "paste" | null>(null);
  const [notice, setNotice] = useState("");
  const [storageError, setStorageError] = useState("");
  const initialized = useRef(false);
  const editor = useRef<HTMLTextAreaElement>(null);
  const eligible = posts.filter(p => p.content_md?.trim());
  const choosePosts = mode ? mode === "posts" : eligible.length > 0;
  const selected = eligible.filter(p => ids.includes(p.id));
  const dirty = draft.trim() !== saved;

  useEffect(() => {
    if (initialized.current) return;
    initialized.current = true;
    try {
      const record = readVoice(localStorage.getItem(storageKey));
      if (record) {
        setSaved(record.profile);
        setDraft(record.profile);
        onChange(record.enabled ? record.profile : "");
      }
    } catch {
      setStorageError("无法读取本机偏好，本次可临时使用。");
    }
  }, [onChange]);

  useEffect(() => {
    function sync(event: StorageEvent) {
      if (event.storageArea !== window.localStorage || (event.key !== null && event.key !== storageKey)) return;
      const record = readVoice(event.newValue);
      const next = record?.profile ?? "";
      setSaved(next);
      if (!dirty) setDraft(next);
      onChange(record?.enabled ? next : "");
      setNotice("其他标签页已更新写作偏好。" + (dirty ? "本页未保存的编辑已保留。" : ""));
    }
    window.addEventListener("storage", sync);
    return () => window.removeEventListener("storage", sync);
  }, [dirty, onChange]);

  function clearSamples() {
    setPasted("");
    setIds([]);
  }

  function extract() {
    const samples = choosePosts ? selected.map(p => p.content_md) : pasted.split(/^---[ \t]*\r?$/m);
    const { profile, count } = extractVoice(samples);
    if (!profile) {
      setNotice("没有找到可分析的正文，请选用或粘贴有内容的范文。");
      return;
    }
    if (dirty && !window.confirm("用提取结果替换尚未保存的偏好？")) return;
    setDraft(profile);
    setNotice("已从 " + count + " 篇范文提取写作习惯。可修改下方文字，保存后生效。");
    editor.current?.focus();
  }

  function apply(profile: string, enabled: boolean) {
    if (!profile && !window.confirm("删除本机写作偏好？原稿会保留。")) return;
    setStorageError("");
    try {
      if (profile) localStorage.setItem(storageKey, JSON.stringify({ profile, enabled }));
      else localStorage.removeItem(storageKey);
    } catch {
      setStorageError("本机存储不可用，此次更改仅在当前页面生效。刷新后请检查启用状态。");
    }
    onChange(enabled ? profile : "");
    setSaved(profile);
    if (enabled || !profile) {
      setDraft(profile);
      clearSamples();
    }
    setNotice(!profile ? "已清除当前偏好。" : enabled ? "写作偏好已应用，下次写稿和改稿时生效。" : "偏好已停用，后续写稿不会附带。");
  }

  return (
    <fieldset disabled={disabled} className="min-w-0 space-y-4 text-sm text-ink">
      <p className="text-[13px] leading-5 text-ink-2">只在本机分析句子、段落和表达习惯。范文不会发给模型。也可跳过范文，直接填写偏好。</p>
      <section className="space-y-3" aria-label="风格参考">
        <div className="section-tabs">
          <button type="button" aria-pressed={choosePosts} onClick={() => setMode("posts")}>我的稿件</button>
          <button type="button" aria-pressed={!choosePosts} onClick={() => setMode("paste")}>粘贴范文</button>
        </div>
        {choosePosts ? (
          <div className="max-h-40 divide-y divide-line overflow-y-auto rounded-lg border border-line">
            {eligible.map(post => (
              <label key={post.id} className="flex cursor-pointer items-center gap-2 px-3 py-2.5 hover:bg-subtle">
                <input type="checkbox" checked={ids.includes(post.id)}
                  onChange={e => setIds(e.target.checked ? [...ids, post.id] : ids.filter(id => id !== post.id))} />
                <span className="min-w-0 flex-1 truncate">{post.title || "无标题"}</span>
                <span className="shrink-0 text-xs text-ink-2">{post.status === "published" ? "已发布" : post.metadata_json?.handwritten ? "手写" : post.metadata_json?.ai_enhanced ? "AI 稿" : "已保存"}</span>
              </label>
            ))}
            {!eligible.length && <p className="p-4 text-center text-[13px] text-ink-2">还没有带正文的稿件，可以粘贴范文。</p>}
          </div>
        ) : (
          <textarea aria-label="范文正文" className={field} value={pasted} onChange={e => setPasted(e.target.value)}
            rows={4} spellCheck={false} autoComplete="off" placeholder="粘贴你的文章。多篇之间用单独一行 --- 分隔。" />
        )}
        <div className="flex flex-wrap items-center gap-2">
          <button type="button" className={button + " bg-accent-soft text-accent-fg"} onClick={extract}
            disabled={choosePosts ? !selected.length : !pasted.trim()}><Fingerprint size={15}/>提取写作习惯</button>
          {choosePosts && selected.length > 0 && <span className="text-xs text-ink-2">已选 {selected.length} 篇</span>}
          {(ids.length > 0 || pasted) && <button type="button" className={button + " ml-auto text-ink-2 hover:bg-subtle"} onClick={clearSamples}>清空参考</button>}
        </div>
      </section>
      <div className="space-y-2 border-t border-line pt-4">
        <div className="flex items-center justify-between gap-2">
          <label htmlFor="studio-voice-profile" className="font-semibold">写作偏好</label>
          <span className="text-xs text-ink-2">{dirty ? "未保存" : value ? "已启用" : "未启用"} · {draft.length} / {LIMIT}</span>
        </div>
        <textarea id="studio-voice-profile" ref={editor} value={draft} rows={5} className={field} maxLength={LIMIT}
          placeholder="比如，先回答读者最关心的问题，再举例解释。多用短句，少用形容词。"
          onChange={e => { setDraft(e.target.value); setNotice(""); }} />
        <p className="text-xs leading-5 text-ink-2">偏好保存在当前浏览器。启用后，已保存的偏好会随 AI 请求发送，请勿填写个人信息或密钥。</p>
        <p role="status" className="text-[13px] text-accent-fg">{notice}</p>
        {storageError && <p role="alert" className="text-[13px] text-amber-700 dark:text-amber-300">{storageError}</p>}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <button type="button" className={button + " bg-accent text-white shadow-action"} disabled={!draft.trim() || (!dirty && !!value)}
          onClick={() => apply(draft.trim(), true)}><Check size={15}/>{!dirty && saved && !value ? "重新启用" : "保存并应用"}</button>
        {value && <button type="button" className={button + " text-ink-2 hover:bg-subtle"} onClick={() => apply(saved, false)}>停用偏好</button>}
        {dirty && <button type="button" className={button + " text-ink-2 hover:bg-subtle"} onClick={() => { setDraft(saved); setNotice(""); }}>撤销编辑</button>}
        {saved && <button type="button" className={button + " ml-auto text-rose-600 hover:bg-subtle dark:text-rose-400"} onClick={() => apply("", false)}><Trash2 size={14}/>删除偏好</button>}
      </div>
    </fieldset>
  );
}
