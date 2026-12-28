import type { ContentSkill } from "@/lib/types";

export const PERSONAL_SKILLS = "aihot.personal-skills.v1";
export const SKILL_PREFS = "aihot.writing-preferences.v1";

type Definition = Pick<ContentSkill, "name" | "description" | "platform" | "tone" | "target_audience" |
  "system_prompt" | "output_structure" | "example_output" | "rules_json" | "enabled">;

export function personalSkill(fields: Definition, previous?: ContentSkill): ContentSkill {
  const now = new Date().toISOString();
  const id = previous?.id || "local-" + (crypto.randomUUID?.() || Array.from(
    crypto.getRandomValues(new Uint8Array(16)), byte => byte.toString(16).padStart(2, "0")).join(""));
  return { ...fields, name: fields.name.trim(), id, slug: previous?.slug || id, is_builtin: false,
    created_at: previous?.created_at || now, updated_at: now, usage_count: previous?.usage_count || 0 };
}

export function readPersonalSkills(raw: string | null): ContentSkill[] {
  const skills: ContentSkill[] = JSON.parse(raw ?? "[]");
  if (!Array.isArray(skills) || !skills.every(s =>
    typeof s?.id === "string" && s.id.startsWith("local-") && s.is_builtin === false && typeof s.enabled === "boolean" &&
    typeof s.slug === "string" && typeof s.rules_json === "object" &&
    (s.rules_json?.reference_url == null || typeof s.rules_json.reference_url === "string") &&
    (s.rules_json?.max_length == null || Number.isFinite(s.rules_json.max_length)) &&
    [s.name, s.tone, s.platform, s.description, s.target_audience, s.system_prompt, s.example_output, s.output_structure]
      .every(f => typeof f === "string") && !!s.rules_json &&
    [s.rules_json.banned_words, s.rules_json.hashtags].every(items => !items || Array.isArray(items) && items.every(t => typeof t === "string"))
  )) throw new Error("无法读取个人技能");
  return skills;
}

export async function importPersonalSkill(markdown: string, references: {filename: string; content: string}[]): Promise<ContentSkill> {
  if (markdown.length > 120000) throw new Error("文件内容过长，请精简后导入。");
  const { parseDocument } = await import("yaml");
  const raw = markdown.replace(/^\uFEFF/, "").replace(/\r\n?/g, "\n").trim();
  const head = raw.match(/^---[ \t]*\n([\s\S]*?)\n---[ \t]*(?:\n|$)/);
  if (raw.startsWith("---\n") && !head) throw new Error("文件头缺少结束行 ---。");
  // Older studio exports contained unquoted hashtag lists, which YAML reads as comments.
  const yaml = head?.[1].replace(/^(hashtags:\s*)\[(\s*#[^\]]*)\]/m,
    (_, key, tags: string) => key + JSON.stringify(tags.split(",").map(tag => tag.trim())));
  let meta: Record<string, unknown> = {};
  if (yaml) {
    try {
      const doc = parseDocument(yaml, { schema: "core" });
      if (doc.errors.length) throw new Error();
      meta = doc.toJS({ maxAliasCount: 0 }) ?? {};
      if (typeof meta !== "object" || Array.isArray(meta)) throw new Error();
    } catch {
      throw new Error("无法解析 SKILL.md 的 YAML 文件头。请检查缩进、引号和字段名。");
    }
  }
  const body = raw.slice(head?.[0].length || 0).trim();
  const chunks = body.split(/^##[ \t]+(System Prompt|Output Structure|Example Output)[ \t]*$/gim);
  const section = (name: string) => {
    const pos = chunks.findIndex((v, i) => i % 2 === 1 && v.toLowerCase() === name);
    return pos === -1 ? "" : chunks[pos + 1].trim();
  };
  const core = section("system prompt") || chunks[0].trim();
  if (!core) throw new Error("文件中没有可用的写作指令。");
  const prompt = [core, ...references.map(ref => "### " + ref.filename + "\n" + ref.content.trim())].join("\n\n");
  if (prompt.length > 30000) throw new Error("写作指令和参考资料合计超过 30000 字，请精简后导入。");
  const field = (key: string) => typeof meta[key] === "string" ? meta[key].trim() : "";
  const list = (value: unknown) => (Array.isArray(value) ? value : typeof value === "string" ? value.split(/[,，]/) : [])
    .filter((v): v is string => typeof v === "string").map(v => v.trim()).filter(Boolean);
  const name = field("name") || body.match(/^#\s+(.+)$/m)?.[1] || "导入的写作技能";
  const platforms: Record<string, RegExp> = {
    wechat: /wechat|公众号|微信长文/i,
    toutiao: /toutiao|头条/i,
    xiaohongshu: /xiaohongshu|小红书|图文笔记/i,
    short_video: /short.video|短视频|口播/i,
    x_post: /x[_-]post|x-single-post|single\s+tweet|单帖|单条推文|单推|280\s*(?:字符|加权)/i,
    x_thread: /thread|串帖|串推|x-growth-content-engine|twitter|\bX\s*平台|推文|发推/i,
    newsletter: /newsletter|专栏|通讯|知乎|github|开源|测评|论文/i,
    custom: /custom/i,
  };
  const requested = field("platform").toLowerCase();
  const platform = requested === "x" ? "x_post" : Object.hasOwn(platforms, requested) ? requested
    : Object.entries(platforms).find(([, pattern]) => pattern.test([field("platform"), name, field("description"), core.slice(0, 300)].join(" ")))?.[0] || "custom";
  return personalSkill({
    name: name.slice(0, 160), platform, description: field("description"), enabled: true,
    tone: field("tone"), target_audience: field("target_audience"), system_prompt: prompt,
    output_structure: section("output structure"), example_output: section("example output"),
    rules_json: {
      include_opinions: meta.include_opinions !== false, include_sources: meta.include_sources !== false,
      include_repo_metrics: meta.include_repo_metrics !== false, language: field("language") || "zh",
      max_length: Math.max(1, Math.min(30000, Number(meta.max_length) || 1500)),
      banned_words: list(meta.banned_words), hashtags: list(meta.hashtags),
    },
  });
}

export async function downloadWritingSkill(skill: ContentSkill) {
  const { stringify } = await import("yaml");
  const { name, platform, description, tone, target_audience, rules_json } = skill;
  const { max_length, language, banned_words, hashtags, include_sources, include_opinions, include_repo_metrics } = rules_json;
  const header = stringify({ name, platform, description, tone, target_audience, max_length, language, banned_words,
    hashtags, include_sources, include_opinions, include_repo_metrics }, { lineWidth: 0 });
  const doc = ["---", header.trimEnd(), "---", "", "## System Prompt", skill.system_prompt,
    "", "## Output Structure", skill.output_structure, "", "## Example Output", skill.example_output].join("\n");
  const cleanSlug =
    (skill.slug || skill.name || "custom-skill")
      .replace(/[^a-zA-Z0-9\u4e00-\u9fff_-]+/g, "-")
      .replace(/^-+|-+$/g, "")
      .slice(0, 60) || "skill";
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([doc], { type: "text/markdown;charset=utf-8" }));
  link.download = `${cleanSlug}.SKILL.md`;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}
