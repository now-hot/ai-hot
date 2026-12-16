// Node 22.15+ · node --test tests/studio-delivery.test.mjs
import { strict as assert } from "node:assert";
import { test } from "node:test";
import { readFileSync } from "node:fs";
import { registerHooks } from "node:module";
import { strFromU8, unzipSync } from "fflate";
import ts from "typescript";

// Load the actual client files, including path aliases, without writing generated JS.
const hooks = registerHooks({
  resolve(specifier, context, next) {
    if (!specifier.startsWith("@/")) return next(specifier, context);
    const ext = specifier.startsWith("@/components/") ? ".tsx" : ".ts";
    return { url: new URL("../src/" + specifier.slice(2) + ext, import.meta.url).href, shortCircuit: true };
  },
  load(url, context, next) {
    if (!/\.tsx?$/.test(url)) return next(url, context);
    const result = ts.transpileModule(readFileSync(new URL(url), "utf8"), {
      fileName: url, compilerOptions: { jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
    });
    return { format: "module", shortCircuit: true, source: result.outputText };
  },
});
const { publication, publicationZip } = await import("@/components/StudioDelivery");
const { readParts, xPosts } = await import("@/components/XPostPreview");
hooks.deregister();

function draft(platform, content, meta = {}, images = []) {
  return publication({
    title: "新标题", content, images,
    post: { platform, title: "旧标题", content_md: "旧稿", extra_instruction: "私人编辑指令", metadata_json: meta },
  });
}

test("current article strips a repeated headline, keeps attributions and excludes old summaries", () => {
  const a = draft("wechat", "# 新标题\r\n\r\n**本周**只向测试组开放。\r\n\r\n## 适用范围\r\n\r\n1. 个人\r\n2. 团队\r\n\r\n来源 · [作者原文](https://example.com/a)", {
    summary: "已面向所有人开放", source_urls: ["https://example.com/a", "https://example.com/a", "javascript:alert(0)"],
  });
  assert.equal(a.summary, "本周只向测试组开放。");
  assert.equal(a.text, "本周只向测试组开放。\n\n适用范围\n\n1. 个人\n2. 团队\n\n来源 · 作者原文（https://example.com/a）");
  assert.deepEqual(a.sources, ["https://example.com/a"]);
  assert.deepEqual(a.issues, []);
});

test("flag new quantities in AI delivery without copying review notes to publication files", async () => {
  const content = "1/2 额度 1,000 GB，已使用 50％，另称节省 20%。\nhttps://example.org/90ms";
  const current = { platform: "wechat", content_md: content, metadata_json: {
    parent_post_id: "p", ai_enhanced: true, summary: "每周节省 28 美元。",
  } };
  const input = { title: "新计划", post: current, content, images: [], reference: "额度 1000GB，已使用 50%。" };
  const fields = publication(input);
  assert.deepEqual(fields.issues, ["上一版未见 20%、28美元。如为推算，请核对计算依据。"]);
  const files = unzipSync(new Uint8Array(await (await publicationZip(fields, [], null)).arrayBuffer()));
  assert.ok(!strFromU8(files["正文.txt"]).includes("请核对"));
  assert.equal(publication({ ...input, reference: undefined }).issues.length, 0);
  assert.equal(publication({ ...input, post: { ...current, metadata_json: { handwritten: true } } }).issues.length, 0);
});

test("AI summary belongs only to the version it describes", async () => {
  const meta = { ai_enhanced: true, summary: "首期试用持续一周。", hooks: ["备选标题"] };
  const fields = draft("wechat", "旧稿", meta);
  assert.equal(fields.summary, meta.summary);
  const files = unzipSync(new Uint8Array(await (await publicationZip(fields, [], null)).arrayBuffer()));
  assert.equal(strFromU8(files["摘要.txt"]), meta.summary);
  assert.equal(draft("wechat", "已取消试用。", meta).summary, "已取消试用。");
  assert.equal(draft("x_post", "旧稿", meta).summary, "");
});

test("advisory edits keep every word and never cut a condition in the summary", () => {
  const text = "限".repeat(121) + "，仅适用于已登记用户。";
  const a = draft("toutiao", text);
  assert.equal(a.text, text);
  assert.equal(a.summary, "");
  assert.ok(draft("wechat", "新标题").issues.length);
  assert.ok(draft("custom", "【待补充观点】").issues.length);
  assert.ok(draft("newsletter", "说明。", { unverified_event_ids: ["story"] }).issues.length);
});

test("X standard limit includes normalized emoji, URLs and the exact numbering", () => {
  assert.equal(xPosts(["中".repeat(140)])[0].length, 280);
  assert.equal(xPosts(["中".repeat(128) + " https://example.com/" + "q".repeat(320)])[0].length, 280);
  assert.equal(xPosts(["👨‍👩‍👧‍👦e\u0301"])[0].length, 3);
  const p = draft("x_thread", "1/2 " + "中".repeat(140) + "\n---\n2/2 后续");
  assert.equal(p.posts[0].length, 284);
  assert.equal(p.posts[1].text, "2/2 后续");
  assert.ok(p.issues.some(issue => issue.includes("280")));
  assert.equal(p.title, "");
  assert.ok(draft("x_thread", "首条\n---\n").issues.length);
});

test("X thread edits renumber imported posts and keep the location of empty slots", async () => {
  const parts = readParts("1/2 甲\r\n---\r\n2/2 乙");
  assert.deepEqual(parts, ["甲", "乙"]);
  assert.equal(xPosts(parts.slice(1))[0].text, "乙");
  const p = draft("x_thread", [...parts, "丙"].join("\n---\n"));
  assert.deepEqual(p.posts.map(row => row.text), ["1/3 甲", "2/3 乙", "3/3 丙"]);
  const archive = unzipSync(new Uint8Array(await (await publicationZip(p, [], null)).arrayBuffer()));
  assert.equal(strFromU8(archive["串帖/02.txt"]), "2/3 乙");
  assert.deepEqual(readParts("甲\n---\n---\n乙"), ["甲", "", "乙"]);
  assert.deepEqual(readParts("1/2 的用户\n---\n剩余用户"), ["1/2 的用户", "剩余用户"]);
  assert.ok(draft("x_thread", "甲\n---\n---\n乙").issues.some(issue => issue.includes("空帖")));
});

test("short-video speech excludes the stage directions but preserves the full script", () => {
  const p = draft("short_video", "【0-5s 开场】\n画面｜打开页面\n口播｜仅对团队开放。\n\n【画面/字幕建议】用户界面【口播台词】下个月再测试。\nhttps://example.com");
  assert.equal(p.text, "仅对团队开放。\n\n下个月再测试。");
  assert.match(p.script, /打开页面/);
  assert.ok(!p.summary.includes("画面"));
});

test("X package contains matching numbered posts and the original local image bytes only", async () => {
  const images = [{ name: "../个人文件名.jpg", src: "data:image/png;base64,iVBORw0KGgo=", after: 2, width: 100 }];
  const p = draft("x_thread", "测试一\n---\n测试二", {}, images);
  const zip = await publicationZip(p, images, null);
  const files = unzipSync(new Uint8Array(await zip.arrayBuffer()));
  assert.deepEqual(Object.keys(files).sort(), ["串帖/01.txt", "串帖/02.txt", "图片/01-第02帖.png", "正文.txt"].sort());
  assert.equal(strFromU8(files["串帖/02.txt"]), "2/2 测试二");
  assert.deepEqual([...files["图片/01-第02帖.png"]], [137, 80, 78, 71, 13, 10, 26, 10]);
});

test("note package separates tags, independently supplied sources and a cover", async () => {
  const images = [{ src: "data:image/jpeg;base64,/9j/2Q==", after: -1 }];
  const p = draft("xiaohongshu", "小组内测。", {
    hashtags: ["#内测", "内测", "AI"], source_urls: ["https://example.com/1", "https://example.com/2"],
  }, images);
  assert.deepEqual(p.tags, ["#内测", "#AI"]);
  const zip = await publicationZip(p, images, null);
  const files = unzipSync(new Uint8Array(await zip.arrayBuffer()));
  assert.equal(strFromU8(files["标题.txt"]), "新标题");
  assert.equal(strFromU8(files["笔记.txt"]), "小组内测。");
  assert.equal(strFromU8(files["来源.txt"]), "https://example.com/1\nhttps://example.com/2");
  assert.equal(strFromU8(files["话题.txt"]), "#内测 #AI");
  assert.ok(files["图片/01-封面.jpg"]);
  const missing = [{ ...images[0], src: "" }];
  await assert.rejects(publicationZip(draft("xiaohongshu", "小组内测。", {}, missing), missing, null), /补齐/);
});
