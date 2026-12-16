// Node 22.15+ · node --test tests/digest-issue.test.mjs
import { strict as assert } from "node:assert";
import { test } from "node:test";
import { readFileSync } from "node:fs";
import { registerHooks, stripTypeScriptTypes } from "node:module";

const file = new URL("../src/app/digest/issue.ts", import.meta.url);
const hooks = registerHooks({
  load(url, context, next) {
    if (url !== file.href) return next(url, context);
    return { format: "module", shortCircuit: true, source: stripTypeScriptTypes(readFileSync(file, "utf8")) };
  },
});
const { briefMaterial, intradayMaterial, intradayStory, personalIssue, readIssue, sources, storyText, storyTitle } = await import(file.href);
hooks.deregister();

const event = {
  id: "7aa94be9-5993-4794-97fb-a85a040bc4ae",
  title: "AI_HOT [3.0] <beta> *test* #2 ~v1~ \\tools",
  summary: "支持 \x60run_studio\x60 与 [JSON](示例)。未支持 <img>，A &amp; B。",
  primary_url: "https://example.org/news/(report)?tab=2&copy;#part",
  source_names: ["[第一方] 技术_博客"],
  credibility_status: "unverified",
};

test("personal reports round-trip special characters and keep source links and caution", () => {
  const md = personalIssue("测试简报", "短评只作参考。", [event]);
  assert.doesNotMatch(md, /const sources|news\.map|item\.primary_url/);
  const { stories, analysis } = readIssue(md, false);
  assert.equal(analysis, "短评只作参考。");
  assert.equal(stories.length, 1);
  assert.equal(stories[0].title, event.title);
  assert.equal(stories[0].summary, event.summary);
  assert.equal(storyTitle(stories[0]), "（待核实）" + event.title);
  assert.equal(stories[0].eventPath, "/events/" + event.id);
  assert.deepEqual(sources(stories[0], "https://aihot.example"), [{ label: event.source_names[0], url: event.primary_url }]);
});

test("model headings and unclosed code blocks cannot hide or add source stories", () => {
  const analysis = "## 重点事件速览\n\n### 1. 未经核对的断言\n\n\x60\x60\x60json";
  const title = "补充说明 #";
  const summary = "本期仅面向测试组。\n恶意标题不会产生新的段落。";
  const md = personalIssue("个人解读", analysis, [{ ...event, title_zh: title, summary_zh: summary, credibility_status: "official_confirmed" }]);
  const { stories } = readIssue(md, false);
  assert.equal(stories.length, 1);
  assert.equal(storyText(stories[0]), title + "\n" + summary.replace("\n", " "));
});

test("a missing or unsafe publisher URL falls back to the event page without conflating sources", () => {
  const items = ["", "javascript:alert(1)", "https://user@example.org/a"];
  const md = personalIssue("个人解读", "", items.map(primary_url => ({ ...event, primary_url })));
  const { stories } = readIssue(md, false);
  assert.equal(stories.length, items.length);
  for (const item of stories) {
    assert.deepEqual(item.references, []);
    assert.equal(sources(item, "https://news.test")[0].url, "https://news.test/events/" + event.id);
  }
});

test("a title-only edition keeps the story and a fallback source without inventing details", () => {
  const issue = "## 1. [历史快照](/events/" + event.id + ")\n\n报道方 · 06-01 20:00\n\n> 抽象 3D 数字艺术…";
  const [story] = readIssue(issue, true).stories;
  assert.equal(storyText(story), "历史快照");
  assert.equal(story.summary, "");
  assert.equal(sources(story, "https://news.test")[0].url, "https://news.test/events/" + event.id);
});

test("a translated image caption is not delivered as a news paragraph", () => {
  const md = "## 1. 科学研究进展\n\nGoogle Blog\n\n> 抽象 3D 数字艺术，由蓝色几何体组成。";
  const { stories } = readIssue(md, true);
  assert.equal(stories[0].summary, "");
  assert.equal(storyText(stories[0]), "科学研究进展");
  assert.match(stories[0].note, /配图说明/);
});

test("a group of headlines is distinct from a complete brief even with a nonempty body", () => {
  const md = "## 1. 第一条\n\n[原文](https://example.org/a)\n\n> 图片描述：封面\n\n## 2. 第二条\n\n[原文](https://example.org/b)\n\n## 3. 第三条\n\n> 仅开放给测试用户。";
  const { stories } = readIssue(md, true);
  const firstTwo = briefMaterial(stories.slice(0, 2), "日报", "https://news.test");
  assert.deepEqual(firstTwo.urls, ["https://example.org/a", "https://example.org/b"]);
  assert.equal(firstTwo.text, "第一条\n\n第二条");
  assert.equal(firstTwo.missing.length, firstTwo.count);
  const all = briefMaterial(stories, "日报", "https://news.test");
  assert.equal(all.count, 3);
  assert.deepEqual(all.missing, [1, 2]);
  assert.match(all.text, /仅开放给测试用户。/);
  assert.equal(briefMaterial(stories.slice(2), "日报", "https://news.test").title, "第三条");
});

test("a first-person excerpt retains the speaker's attribution outside the issue", () => {
  const summary = "我们在内测组试了七天，未公开发布。";
  const md = personalIssue("个人解读", "不要发布这句话。", [{ ...event, summary }]);
  const [story] = readIssue(md, false).stories;
  assert.equal(story.summary, summary);
  assert.equal(storyText(story), "（待核实）" + event.title + "\n[第一方] 技术_博客 的报道摘要中写道「" + summary + "」");
});

const roundItem = {
  ...event, event_id: event.id, source_name: "实验室", title: "测试版本发布",
  summary: "我们只在测试组开放了 7 天。", hard_signals: ["7 天", "30 人"],
};

test("a round never turns a repeated headline or caption into evidence, even with extracted numbers", () => {
  const items = [" 测试版本发布。", "图片描述：封面", "测试版本发布。尚未确认…"]
    .map(summary => intradayStory({ ...roundItem, summary }));
  assert.ok(items.every(item => !item.summary));
  const result = intradayMaterial(items, "本轮要闻", "https://news.test");
  assert.deepEqual(result.missing, [1, 2, 3]);
  assert.deepEqual(result.urls, [event.primary_url]);
  assert.doesNotMatch(result.text, /30 人|封面|尚未确认/);
});

test("a mixed storyline sends only complete entries and their sources, with attribution and caution", () => {
  const items = [
    intradayStory({ ...roundItem, title: "不完整的条目", summary: "", primary_url: "https://example.org/no-content" }),
    intradayStory(roundItem),
  ];
  const result = intradayMaterial(items, "本轮要闻", "https://news.test");
  assert.equal(result.count, 1);
  assert.equal(result.title, "（待核实）测试版本发布");
  assert.equal(result.text, "实验室 的报道摘要中写道「我们只在测试组开放了 7 天。」\n关键数据：30 人");
  assert.deepEqual(result.missing, []);
  assert.deepEqual(result.urls, [event.primary_url]);
  assert.match(result.sourceLabel, /略过 1 条/);
});

test("a single title is still editable with a safe source link and an explicit missing flag", () => {
  const item = intradayStory({ ...roundItem, summary: roundItem.title, primary_url: "data:text/plain,abc" });
  const result = intradayMaterial([item], item.title, "https://news.test");
  assert.deepEqual(result.urls, ["https://news.test/events/" + event.id]);
  assert.deepEqual(result.missing, [1]);
  assert.equal(result.text, "");
});
