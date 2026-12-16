// Node 22.15+ · node --test tests/studio-versions.test.mjs
import { strict as assert } from "node:assert";
import { test } from "node:test";
import { readFileSync } from "node:fs";
import { registerHooks } from "node:module";
import { renderToStaticMarkup } from "react-dom/server";
import { createElement } from "react";
import ts from "typescript";

const file = new URL("../src/components/StudioVersions.tsx", import.meta.url);
const hooks = registerHooks({
  load(url, context, next) {
    if (url !== file.href) return next(url, context);
    const result = ts.transpileModule(readFileSync(file, "utf8"), {
      fileName: url, compilerOptions: { jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
    });
    return { format: "module", shortCircuit: true, source: result.outputText };
  },
});
const { studioVersions, compareDrafts, StudioVersions, draftRange, revisionExcerpt, replaceExcerpt } = await import(file.href);
hooks.deregister();

test("selected replacements use exact Unicode positions and preserve surrounding line breaks", () => {
  const original = "🐱同一句\r\n\r\n  同一句  \r\n后记";
  const visible = original.replaceAll("\r\n", "\n");
  const range = draftRange(original, visible.lastIndexOf("  同一句"), visible.lastIndexOf("\n"));
  assert.deepEqual(range, { start: 10, text: "同一句" });
  assert.equal(revisionExcerpt(original, range).before, "🐱同一句\r\n\r\n  ");
  const next = replaceExcerpt(original, range, JSON.stringify({ replacement: "另一句" }));
  assert.equal(next.content_md, "🐱同一句\r\n\r\n  另一句  \r\n后记");
  assert.equal(draftRange(original, 0, 0), null);
  assert.equal(draftRange(original, 5, 8), null);
});

test("an excerpt shares limited context and fails closed on stale, empty or whole-document replies", () => {
  const body = "甲".repeat(175) + "换掉这句" + "乙".repeat(200);
  const selection = draftRange(body, 175, 179);
  const req = revisionExcerpt(body, selection);
  assert.equal(req.before.length, 160);
  assert.equal(req.after.length, 160);
  assert.equal(req.selected, "换掉这句");
  assert.throws(() => revisionExcerpt("变" + body, selection), /重新选/);
  assert.throws(() => replaceExcerpt(body, selection, "{"), /保留/);
  assert.throws(() => replaceExcerpt(body, selection, JSON.stringify({ replacement: body })), /保留/);
  assert.throws(() => replaceExcerpt(body, selection, JSON.stringify({ replacement: "换掉这句" })), /没有改动/);
  for (const extra of [{replacement:"确实写了", content_md:body}, {replacement:"标".repeat(12001)}, {replacement:"短标题\n新句子"}]) {
    assert.throws(() => replaceExcerpt(body, selection, JSON.stringify(extra), "短标题"), /保留/);
  }
  assert.throws(() => replaceExcerpt(body, selection, JSON.stringify({ replacement: " " })), /保留/);
});

function draft(id, day, parent) {
  return {
    id, title: "同名稿件", content_md: "旧正文", platform: "wechat",
    metadata_json: { parent_post_id: parent },
    created_at: new Date(2026, 0, day).toISOString(),
  };
}

test("only explicit draft links join branches, with current edits winning over stored copies", () => {
  const first = draft("first", 1);
  const second = draft("second", 2, "first");
  const sibling = draft("sibling", 3, "first");
  const active = { ...second, title: "编辑中", content_md: "尚未保存" };
  const tail = draft("tail", 4, "sibling");
  const history = [tail, second, draft("other", 9), first, sibling, second, draft("private", 5, "other")];
  assert.deepEqual(studioVersions(history, active), [first, active, sibling, tail]);
  assert.deepEqual(studioVersions(history, first), [first, second, sibling, tail]);
  assert.deepEqual(studioVersions([], active), [active]);
  assert.equal(history[1].content_md, "旧正文");
});

test("a missing parent links surviving siblings, dangling, empty and cyclic IDs stay isolated", () => {
  const orphan = draft("a", 1, "gone");
  const sibling = draft("b", 2, "gone");
  const cycleA = draft("x", 3, "y");
  const cycleB = draft("y", 4, "x");
  const self = draft("self", 5, "self");
  const loose = draft("z", 6, "");
  const history = [orphan, sibling, cycleA, cycleB, loose, self, draft("other", 7, "")];
  assert.deepEqual(studioVersions(history, orphan), [orphan, sibling]);
  assert.deepEqual(studioVersions(history, cycleB), [cycleA, cycleB]);
  assert.deepEqual(studioVersions(history, self), [self]);
  assert.deepEqual(studioVersions(history, loose), [loose]);
  const invalid = draft("invalid", 8, 123);
  assert.deepEqual(studioVersions(history, invalid), [invalid]);
});

test("insertions, deletions and replacements stay aligned to unchanged paragraphs", () => {
  assert.deepEqual(compareDrafts("甲\r\n\r\n乙\r\n\r\n丙\r\n\r\n丁", "导语\n\n甲\n\n新段落\n\n丙"), [
    { before: undefined, after: "导语" }, { before: "甲", after: "甲" },
    { before: "乙", after: "新段落" }, { before: "丙", after: "丙" },
    { before: "丁", after: undefined },
  ]);
  assert.deepEqual(compareDrafts("", ""), []);
  assert.deepEqual(compareDrafts("", "开头"), [{ before: undefined, after: "开头" }]);
});

test("comparison preserves both texts, including repeated paragraphs, emoji and long submissions", () => {
  const book = Array.from({ length: 9000 }, (_, index) => "原段落 " + index).join("\n\n");
  for (const [before, after] of [
    ["甲\n\n甲\n\n乙", "甲\n\n乙\n\n乙"],
    ["初稿 😃\n\n---\n\n结束", "结束\n\n初稿 😀"],
    [book, "导语\n\n" + book + "\n\n补注"],
    [book, ""],
  ]) {
    const rows = compareDrafts(before, after);
    assert.ok(rows.length <= 640);
    assert.equal(rows.map(r => r.before).filter(s => s !== undefined).join("\n\n"), before);
    assert.equal(rows.map(r => r.after).filter(s => s !== undefined).join("\n\n"), after);
  }
});

function render(versions, active) {
  return renderToStaticMarkup(createElement(StudioVersions, {
    versions, active, platformName: id => id === "wechat" ? "微信公众号" : "X 单帖",
    onOpen: () => assert.fail("unexpected navigation"), onClose: () => assert.fail("unexpected close"),
  }));
}

test("default comparison chooses direct parent ahead of newer branches and marks Chinese and emoji edits", () => {
  const first = { ...draft("a", 1), title: "旧标题", content_md: "这个😀不错" };
  const sibling = { ...draft("b", 2, "a"), content_md: "无关支线正文" };
  const active = { ...draft("c", 3, "a"), platform: "x_post", title: "新标题", content_md: "这个😅不错", extra_instruction: "换掉示例" };
  const html = render([first, sibling, active], active);
  assert.match(html, /打开第 1 版/);
  assert.match(html, /<mark[^>]*>新<\/mark>标题/);
  assert.match(html, /<mark[^>]*>😀<\/mark>不错/);
  assert.match(html, /<mark[^>]*>😅<\/mark>不错/);
  assert.match(html, /当前第 3 版/);
  assert.match(html, /换掉示例/);
  assert.match(html, /只看变化/);
  assert.doesNotMatch(html, /无关支线正文/);
});

test("the original can reopen newer drafts and comparisons always use live editor content", () => {
  const first = draft("a", 1);
  const next = draft("b", 2, "a");
  assert.match(render([first], first), /暂无其他版本/);
  assert.match(render([first, next], first), /两版标题和正文相同/);
  const html = render([first, next], { ...first, content_md: "尚未保存的改动" });
  assert.match(html, /打开第 2 版/);
  assert.match(html, /尚未保存的改动/);
});
