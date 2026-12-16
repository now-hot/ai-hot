import { fromMarkdown } from "mdast-util-from-markdown";
import type { Nodes } from "mdast";
import type { EventCard, IntradayBriefItem } from "@/lib/types";

type Reference = { label: string; url: string };
export type Story = {
  title: string;
  summary: string;
  note: string;
  detail: string;
  references: Reference[];
  eventPath?: string;
  readings: string[];
  caution: string;
};

// Work only from the saved issue. An event's live summary can change after publication.
function plain(node: Nodes): string {
  if (node.type === "html" || node.type === "definition" || node.type === "image") return "";
  if (node.type === "break") return "\n";
  if ("value" in node) return node.value;
  if (!("children" in node)) return "";
  return node.children.map(plain).join(node.type === "root" || node.type === "list" ? "\n" : "");
}

export function publicLink(raw: string): string {
  try {
    const url = new URL(raw);
    if (url.username || url.password || !/^https?:$/.test(url.protocol)) return "";
    return url.href;
  } catch {
    return "";
  }
}

// Keep news, its attribution and personal commentary separate even when the
// model emits headings or code fences. Only the issue itself owns the headings.
export function personalIssue(title: string, analysis: string, news: EventCard[]) {
  const inline = (value: string) => value.replace(/\s+/g, " ").trim()
    .replace(/[\\[\]<>*_~&#\x60]/g, c => "\\" + c);
  const paragraphs = analysis.split(/\r?\n\s*\r?\n/).map(inline).filter(Boolean);
  const reports = news.map((item, i) => {
    const url = publicLink(item.primary_url);
    const summary = item.summary_zh?.trim() || item.summary;
    const label = inline(item.title_zh?.trim() || item.title);
    const headline = /^[a-f0-9-]{36}$/i.test(item.id) ? "[" + label + "](/events/" + item.id + ")" : label;
    const source = item.source_names?.length === 1 ? inline(item.source_names[0]) : "";
    const attribution = source || (url ? inline(new URL(url).hostname) : "");
    const caution = ["unverified", "community_buzz"].includes(item.credibility_status);
    return [
      "### " + (i + 1) + ". " + headline,
      caution && "- **标签**：待核实",
      summary && "- **事实摘要**：" + inline(summary),
      url && "- **原始来源**：[" + attribution + "](" + url.replace(/[()&]/g, c => "\\" + c) + ")",
    ].filter(Boolean).join("\n");
  });
  return ["# " + title, "## 本期趋势总览（AI 提炼）", ...paragraphs, "## 重点事件速览", ...reports].join("\n\n");
}

function references(node: Nodes): Reference[] {
  if (node.type === "link") {
    const url = publicLink(node.url);
    return url ? [{ label: plain(node), url }] : [];
  }
  return "children" in node ? node.children.flatMap(references) : [];
}

function cleanExcerpt(story: Story) {
  story.summary = story.summary.trim();
  if (/^(?:抽象\s*(?:3D|三维)\s*数字艺术|图片描述[：:]|插图说明[：:]|(?:an? )?(?:abstract 3d |illustration of |image of ))/i.test(story.summary)) {
    story.note = "此段疑似配图说明，转稿只带标题和来源。";
    story.summary = "";
  } else if (/(?:…|\.{3})\s*$/.test(story.summary)) {
    // The previous edition format truncated excerpts at 240 characters.
    const end = Array.from(story.summary.matchAll(/[。！？](?:[”’」』])?|[.!?](?:["'])?(?=\s)/gu)).at(-1);
    story.note = "原摘录末句不完整，转稿已略去残句。";
    story.summary = end ? story.summary.slice(0, (end.index || 0) + end[0].length) : "";
  }
  const comparable = (text: string) => text.replace(/\s+/g, " ").trim().replace(/[。.!！?？]+$/u, "");
  if (comparable(story.summary) === comparable(story.title)) story.summary = "";
}

// Use the selected round's own text. Later event updates may postdate the snapshot.
export function intradayStory(item: IntradayBriefItem): Story & IntradayBriefItem {
  const url = publicLink(item.primary_url);
  const row = {
    ...item, primary_url: url, note: "", detail: item.source_name, readings: [],
    references: url ? [{ label: item.source_name, url }] : [],
    eventPath: "/events/" + encodeURIComponent(item.event_id),
    caution: ["unverified", "community_buzz"].includes(item.credibility_status) ? "待核实" : "",
  };
  cleanExcerpt(row);
  return row;
}

export function readIssue(markdown: string, edition: boolean) {
  const stories: Story[] = [];
  const tree = fromMarkdown(markdown);
  const items = tree.children;
  const section = items.map(n => n.type === "heading" && n.depth === 2 ? plain(n) : "").lastIndexOf("重点事件速览");
  const discussion = items.findIndex((n, i) => i > section && n.type === "heading" && plain(n) === "社区观点与 AI 圈热议");
  const overview = items.findIndex(n => n.type === "heading" && plain(n) === "本期趋势总览（AI 提炼）");
  const start = (i: number) => items[i]?.position?.start.offset ?? markdown.length;
  const analysis = !edition && overview >= 0 && section > overview
    ? markdown.slice(start(overview + 1), start(section)).trim() : "";
  const community = !edition && discussion >= 0
    ? markdown.slice(start(discussion), start(items.findIndex((n, i) => i > discussion && n.type === "thematicBreak"))).trim() : "";

  let story: Story | undefined;
  for (const [i, node] of items.entries()) {
    if (!edition && (section < 0 || i < section || (discussion >= 0 && i >= discussion))) continue;
    if (node.type === "heading") {
      story = undefined;
      if (node.depth !== (edition ? 2 : 3) || !/^\d+[.、]\s*/.test(plain(node))) continue;
      const link = node.children.find(n => n.type === "link" && /^\/events\/[a-f0-9-]{36}$/i.test(n.url));
      const title = plain(node).replace(/^\d+[.、]\s*/, "").trim();
      story = {
        title, summary: "", detail: "", note: "", references: [], readings: [], caution: "",
        eventPath: link?.type === "link" ? link.url : undefined,
      };
      stories.push(story);
    } else if (story && edition && node.type === "paragraph") {
      story.detail = plain(node);
      story.references = references(node);
    } else if (story && edition && node.type === "blockquote") {
      story.summary = plain(node);
    } else if (story && !edition && node.type === "list") {
      for (const item of node.children) {
        const line = plain(item);
        if (line.startsWith("事实摘要：")) story.summary = line.slice(5).trim();
        if (line.startsWith("原始来源：")) story.references = references(item);
        if (line.startsWith("标签：")) {
          story.detail = line.split(" ｜ ").slice(0, 2).map(field => field.split("：").at(-1)).join(" · ");
          if (/待核实|社区热议/.test(story.detail)) story.caution = "待核实";
        }
        if (/^(AI 核心变化|开发者影响)：/.test(line)) story.readings.push(line);
      }
    }
  }
  for (const item of stories) cleanExcerpt(item);
  return { stories, analysis, community, legacy: !edition && section < 0 };
}

export function storyTitle(item: Story) {
  return item.caution ? "（" + item.caution + "）" + item.title : item.title;
}

export function storySummary(item: Story) {
  // Keep first-person accounts in the source's voice when moving them into an author's draft.
  if (!/^(?:我们|我[在用的把看将有从已对今刚最是]|(?:I|We)\b)/iu.test(item.summary)) return item.summary;
  const label = item.references.length === 1 ? item.references[0].label : "";
  const source = label && !/^(原文|原始报道)$/.test(label) ? label : "";
  return (source ? source + " 的报道摘要" : "报道摘要") + "中写道「" + item.summary + "」";
}

export function storyText(item: Story) {
  return [storyTitle(item), storySummary(item)].filter(Boolean).join("\n");
}

export function sources(item: Story, origin: string) {
  if (item.references.length || !item.eventPath) return item.references;
  return [{ label: item.detail || "AI HOT", url: origin + item.eventPath }];
}

// A list of headlines has non-empty text even when no entry contains evidence.
export function briefMaterial(selected: Story[], issueTitle: string, origin: string) {
  const single = selected.length === 1;
  return {
    title: single ? storyTitle(selected[0]) : issueTitle,
    text: single ? storySummary(selected[0]) : selected.map(storyText).join("\n\n"),
    urls: [...new Set(selected.flatMap(item => sources(item, origin).map(s => s.url)))],
    missing: selected.flatMap((item, i) => item.summary.trim() ? [] : [i + 1]),
    count: selected.length,
  };
}

export function intradayMaterial(items: (Story & IntradayBriefItem)[], title: string, origin: string) {
  const complete = items.filter(item => item.summary);
  // A mixed storyline can still be written from its complete entries. If none
  // qualify, keep the headlines and source links so Studio can ask for facts.
  const selected = complete.length ? complete : items;
  const skipped = items.length - selected.length;
  const stories = selected.map(item => {
    const signals = item.hard_signals.filter(s => !item.title.includes(s) && !item.summary.includes(s));
    return item.summary && signals.length
      ? { ...item, summary: storySummary(item) + "\n关键数据：" + signals.join(" · ") }
      : item;
  });
  return {
    ...briefMaterial(stories, title, origin),
    sourceLabel: skipped ? "AI 日报 · 已略过 " + skipped + " 条只有标题的线索" : "AI 日报精选素材",
  };
}
