// Node 22.15+ · node --test tests/studio-voice.test.mjs
import { strict as assert } from "node:assert";
import { test } from "node:test";
import { readFileSync } from "node:fs";
import { registerHooks } from "node:module";
import { renderToStaticMarkup } from "react-dom/server";
import { createElement } from "react";
import ts from "typescript";

const file = new URL("../src/components/StudioVoice.tsx", import.meta.url);
const hooks = registerHooks({
  load(url, context, next) {
    if (url !== file.href) return next(url, context);
    const result = ts.transpileModule(readFileSync(file, "utf8"), {
      fileName: url, compilerOptions: { jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
    });
    return { format: "module", shortCircuit: true, source: result.outputText };
  },
});
const { extractVoice, readVoice, StudioVoice } = await import(file.href);
hooks.deregister();

test("empty input, quotations, code and links alone cannot create a writing preference", () => {
  const ignored = ["", "# 另一位作者", "> 你读过别人的话吗？", "\x60\x60\x60js\nsample()\n\x60\x60\x60", "https://example.org/private", "![人物](https://example.org/a.png)"];
  assert.deepEqual(extractVoice(ignored), { profile: "", count: 0 });
});

test("only style cues survive, even if the source contains names, numbers and private text", () => {
  const { profile, count } = extractVoice([
    "你读过傅星河的手稿吗？\n\n## 研究记录\n\n- 仅限银河项目 1200 名客户。\n- 私密代码 hiddenExample999。\n\n[原文](https://example.org/secret)\n\n如果时间有限，你会怎么选？",
  ]);
  assert.equal(count, 1);
  for (const token of ["傅星河", "手稿", "研究记录", "银河项目", "私密代码", "原文", "你会怎么选"]) {
    assert.ok(!profile.includes(token));
  }
  assert.doesNotMatch(profile, /[0-9a-z]/i);
  assert.match(profile, /问题开篇/);
  assert.match(profile, /小标题/);
  assert.match(profile, /清单/);
  assert.match(profile, /第二人称/);
  assert.match(profile, /适用范围/);
  assert.match(profile, /结尾/);
  assert.ok(profile.length <= 600);
});

test("one unusually long sample does not outweigh two short ones", () => {
  const long = "一般而言，在展开细节时，术语和前置条件需要用完整且逻辑相连的句子展开才能帮助读者理解上下文。";
  const mixed = extractVoice([long.repeat(80), "你看过原文吗？\n\n先看开头再读结尾。", "你想试试看吗？\n\n第一步写下目标。"]);
  assert.equal(mixed.count, 3);
  assert.match(mixed.profile, /短句/);
  assert.match(mixed.profile, /操作先后/);
  assert.match(mixed.profile, /问题开篇/);
  assert.doesNotMatch(mixed.profile, /完整的长句/);
  assert.match(extractVoice([long]).profile, /完整的长句/);
});

test("local preferences preserve opt-out and ignore invalid or extra fields", () => {
  for (const raw of [null, "{}", "invalid", '{"enabled":1,"profile":"文字"}', JSON.stringify({ enabled: true, profile: "长".repeat(601) })]) {
    assert.equal(readVoice(raw), null);
  }
  assert.deepEqual(readVoice(JSON.stringify({ profile: "  用口语。 ", enabled: false, samples: ["原稿不应保留"] })), {
    profile: "用口语。", enabled: false,
  });
});

test("history is opt-in and never renders private body text in the sample picker", () => {
  const html = renderToStaticMarkup(createElement(StudioVoice, {
    posts: [
      { id: "a", title: "手写文章", content_md: "绝密正文", metadata_json: { handwritten: true } },
      { id: "b", title: "已刊文章", content_md: "绝密正文", status: "published" },
      { id: "c", title: "空白标题", content_md: "" },
    ],
    value: "", disabled: false, onChange: () => assert.fail("must not apply during rendering"),
  }));
  assert.match(html, /手写文章/);
  assert.match(html, /已刊文章/);
  assert.doesNotMatch(html, /checked|绝密正文|空白标题/);
});
