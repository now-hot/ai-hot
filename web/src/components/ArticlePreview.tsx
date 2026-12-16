"use client";

import { memo, useEffect, useMemo, useRef, useState } from "react";
import { AlignLeft, Copy, Download, ExternalLink, Files } from "lucide-react";
import Markdown from "react-markdown";
import { fromMarkdown } from "mdast-util-from-markdown";
import { copyImage, imageFilename, type StudioImage } from "@/lib/studioMedia";

type ArticleProps = {
  title: string;
  content: string;
  platform: "wechat" | "toutiao";
  focused?: boolean;
  controls?: boolean;
  showTools?: boolean;
  images: StudioImage[];
};

const action = "inline-flex min-h-9 items-center gap-1.5 rounded-lg px-2.5 text-xs font-medium hover:bg-subtle disabled:opacity-50";

export function articleBody(content: string, title: string) {
  return content.trim().replace(/^(?:#{1,2}[ \t]+)?([^\n]+)\n/, (line, first: string) =>
    first.trim() === title.trim() ? "" : line).trim();
}

// Use the same CommonMark boundaries as the renderer. Blank lines inside code,
// blockquotes or a list must not become independent insertion points.
export function articleBlocks(content: string, title: string) {
  const body = articleBody(content, title);
  const offset = content.lastIndexOf(body);
  return fromMarkdown(body).children.filter(node => node.type !== "definition" && node.type !== "html").map(node => {
    const start = offset + (node.position?.start.offset ?? 0);
    const end = offset + (node.position?.end.offset ?? 0);
    return { start, end, text: content.slice(start, end) };
  });
}

function placePictures(images: StudioImage[]) {
  return () => (tree: ReturnType<typeof fromMarkdown>) => {
    const blocks = tree.children.filter(node => node.type !== "definition" && node.type !== "html");
    // Only the plugin can create a figure. Raw markup and Markdown images stay disabled.
    for (let i = images.length - 1; i >= 0; i--) {
      const prev = blocks[Math.min(images[i].after, blocks.length) - 1];
      const index = prev ? tree.children.indexOf(prev) + 1 : 0;
      tree.children.splice(index, 0, {
        type: "thematicBreak", data: { hName: "figure", hProperties: { value: String(i) } },
      });
    }
  };
}

// Resolve actual paste targets from the same CommonMark tree as the preview.
// Keep explicit quotes and attributions. Raw HTML and remote images never enter the output.
export function articleText(body: string) {
  const root = fromMarkdown(body);
  const links = new Map(root.children.flatMap(n => n.type === "definition" ? [[n.identifier, n.url] as const] : []));
  function plain(node: typeof root.children[number]): string {
    switch (node.type) {
      case "text": case "code": case "inlineCode": return node.value;
      case "break": return "\n";
      case "list": return node.children.map((child, i) =>
        (node.ordered ? String((node.start ?? 1) + i) + ". " : "• ") + plain(child)).join("\n");
      case "listItem": case "blockquote": return node.children.map(plain).join("\n");
      case "link": case "linkReference": {
        const label = node.children.map(plain).join("");
        const href = node.type === "link" ? node.url : links.get(node.identifier);
        return href && /^https?:\/\//i.test(href) && label !== href ? label + "（" + href + "）" : label;
      }
      default: return "children" in node ? node.children.map(plain).join("") : "";
    }
  }
  const text = root.children.map(plain).filter(Boolean).join("\n\n").trim();
  const first = root.children.find(n => n.type === "paragraph");
  const lead = (first ? plain(first) : text).replace(/\s+/g, " ").trim();
  // Offer a complete sentence only. Cutting at a fixed character might remove a condition.
  const sentences = lead.match(/[^。！？!?]*[。！？!?]+[”’」』]?|[^。！？!?]+$/gu) ?? [];
  let summary = "";
  for (const sentence of sentences) {
    if (Array.from(summary + sentence).length > 120) break;
    summary += sentence;
  }
  return { text, summary: summary.trim() };
}

export async function copyArticle(article: HTMLElement, plain: string) {
  if (navigator.clipboard?.write && typeof ClipboardItem !== "undefined") {
    try {
      await navigator.clipboard.write([new ClipboardItem({
        "text/html": new Blob([article.outerHTML], { type: "text/html" }),
        "text/plain": new Blob([plain], { type: "text/plain" }),
      })]);
      return true;
    } catch {
      // Embedded browsers may allow plain text only.
    }
  }
  if (!plain) throw new Error("当前浏览器无法复制配图。");
  await navigator.clipboard.writeText(plain);
  return false;
}

export function articleDocument(node: HTMLElement, title: string, localPictures?: string[]) {
  const doc = document.implementation.createHTMLDocument(title);
  doc.documentElement.lang = "zh-CN";
  doc.head.insertAdjacentHTML("afterbegin", '<meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">');
  doc.body.style.cssText = "max-width:680px;margin:32px auto;padding:0 20px;overflow-wrap:anywhere";
  // A detached document keeps relative assets in a ZIP from being fetched on the site.
  const copy = doc.importNode(node, true);
  if (localPictures) {
    const imgs = copy.querySelectorAll("img");
    if (imgs.length !== localPictures.length) throw new Error("图文位置已变化，请核对配图后再导出。");
    imgs.forEach((img, i) => img.setAttribute("src", localPictures[i]));
  } else {
    const headline = doc.createElement("h1");
    headline.textContent = title;
    doc.body.append(headline);
  }
  doc.body.append(copy);
  return "<!doctype html>" + doc.documentElement.outerHTML;
}

export const ArticleSection = memo(function ArticleSection({ body, wechat, images, articleRef }: {
  body: string; wechat: boolean; images: StudioImage[]; articleRef: React.Ref<HTMLElement>;
}) {
  const accent = wechat ? "#087958" : "#bb342d";
  const heading = {
    color: "#18212c", fontSize: wechat ? "18px" : "20px", fontWeight: 700,
    lineHeight: 1.55, margin: "24px 0 12px", borderLeft: `3px solid ${accent}`, paddingLeft: "10px",
  };
  return (
    <section ref={articleRef} style={{ fontFamily: "system-ui, PingFang SC, Microsoft YaHei, sans-serif",
      fontSize: "16px", color: "#2a3038", lineHeight: wechat ? 1.9 : 1.8, overflowWrap: "anywhere" }}>
      <Markdown skipHtml disallowedElements={["img"]} remarkPlugins={images.length ? [placePictures(images)] : []} components={{
        figure: ({ node }) => {
          const image = images[Number(node?.properties.value)];
          if (!image?.src) return null;
          return (
            <figure style={{ margin: "20px auto", width: `${image.width}%`, textAlign: "center" }}>
              <img src={image.src} alt={image.caption || image.card?.text || "配图"}
                style={{ display: "block", width: "100%", height: "auto", margin: "0 auto" }} />
              {image.caption && <figcaption style={{ marginTop: "8px", fontSize: "13px", color: "#687386", lineHeight: 1.6 }}>
                {image.caption}
              </figcaption>}
            </figure>
          );
        },
        h1: ({ children }) => <h2 style={heading}>{children}</h2>,
        h2: ({ children }) => <h2 style={heading}>{children}</h2>,
        h3: ({ children }) => <h3 style={{ margin: "22px 0 10px", color: accent, fontSize: "17px", fontWeight: 700 }}>{children}</h3>,
        p: ({ children }) => <p style={{ margin: "0 0 16px", whiteSpace: "pre-line" }}>{children}</p>,
        strong: ({ children }) => <strong style={{ color: wechat ? accent : "#111827", fontWeight: 700 }}>{children}</strong>,
        blockquote: ({ children }) => <blockquote style={{ margin: "18px 0", padding: "12px 14px 1px", color: "#485366",
          borderLeft: `3px solid ${accent}`, backgroundColor: wechat ? "#f0f8f5" : "#fff5f2" }}>{children}</blockquote>,
        ul: ({ children }) => <ul style={{ listStyle: "disc", paddingLeft: "24px", marginBottom: "16px" }}>{children}</ul>,
        ol: ({ children, start }) => <ol start={start} style={{ listStyle: "decimal", paddingLeft: "24px", marginBottom: "16px" }}>{children}</ol>,
        pre: ({ children }) => <pre style={{ backgroundColor: "#f5f6f8", padding: "12px", whiteSpace: "pre-wrap", fontSize: "14px" }}>{children}</pre>,
        a: ({ href, children }) => href && /^https?:\/\//i.test(href)
          ? <a href={href} style={{ color: accent, textDecoration: "underline" }} target="_blank" rel="noopener noreferrer">{children}</a>
          : <span>{children}</span>,
      }}>{body}</Markdown>
    </section>
  );
});

export const ArticlePreview = memo(function ArticlePreview({ title, content, platform, focused = false, controls = true, showTools = true, images: allImages }: ArticleProps) {
  const images = useMemo(() => allImages.filter(image => image.after !== -1), [allImages]);
  const covers = allImages.filter(image => image.after === -1);
  const article = useRef<HTMLElement>(null);
  const [notice, setNotice] = useState("");
  const [manual, setManual] = useState("");
  const [headings, setHeadings] = useState<string[]>([]);
  const wechat = platform === "wechat";
  const body = articleBody(content, title);
  const missing = images.some(image => !image.src);
  const empty = !body && !images.length;
  useEffect(() => {
    setNotice("");
    setManual("");
    const nodes = article.current?.querySelectorAll("h2, h3");
    setHeadings(nodes ? Array.from(nodes, node => node.textContent || "") : []);
  }, [body, platform, images]);

  async function copy(kind: "rich" | "plain" | "summary") {
    const node = article.current;
    if (!node) return;
    setManual("");
    const { text: plain, summary } = articleText(body);
    const text = kind === "summary" ? summary : plain;
    if (!text && (kind !== "rich" || !images.length)) {
      setNotice(kind === "summary" ? "首句过长，请自行提炼摘要。" : "暂无可复制的正文。");
      return;
    }
    try {
      if (kind === "rich") {
        const rich = await copyArticle(node, plain);
        setNotice(!rich ? "当前浏览器仅复制了纯文本" : images.length ? `已复制正文和 ${images.length} 张配图。若平台过滤图片，请逐张上传。` : "已复制排版正文");
      } else {
        await navigator.clipboard.writeText(text);
        setNotice(kind === "summary" ? "已复制首段摘要" : "已复制纯文本正文");
      }
    } catch {
      setManual(text);
      setNotice("剪贴板不可用，请手动复制。");
    }
  }

  function download() {
    const node = article.current;
    if (!node) return;
    const html = articleDocument(node, title);
    const file = new Blob([html], { type: "text/html;charset=utf-8" });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(file);
    link.download = `${title.replace(/[\\/:*?"<>|]/g, "").trim().slice(0, 80) || platform}.html`;
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  }

  return (
    <div className="min-w-0 space-y-3">
      {((controls && (!focused || showTools)) || headings.length > 1) && (
        <div className="sticky top-0 z-10 flex flex-wrap items-center gap-1 bg-canvas py-1 text-ink-2">
          {controls && (!focused || showTools) && (
            <>
              <button type="button" disabled={empty || missing} onClick={() => void copy("rich")}
                className={`${action} bg-accent-soft text-accent-fg`}><Copy size={15} />{images.length ? "复制图文" : "复制排版正文"}</button>
              <button type="button" disabled={!body} onClick={() => void copy("summary")}
                className={action}><AlignLeft size={15} />复制摘要</button>
              <button type="button" disabled={empty || missing} onClick={download}
                className={`${action} ${showTools ? "" : "max-md:hidden"}`}><Download size={15} />导出 HTML</button>
              {showTools && (
                <>
                  <button type="button" disabled={!body} onClick={() => void copy("plain")}
                    className={action}><Files size={15} />复制纯文本正文</button>
                  <a className={`${action} text-accent-fg`} target="_blank" rel="noopener noreferrer"
                    href={wechat ? "https://mp.weixin.qq.com/" : "https://mp.toutiao.com/"}>
                    {wechat ? "公众号后台" : "头条号后台"}<ExternalLink size={14} />
                  </a>
                </>
              )}
            </>
          )}
          {headings.length > 1 && (
            <select aria-label="跳转章节" value="" className="ml-auto h-9 w-20 truncate rounded-md bg-surface px-1 text-xs font-medium hover:bg-subtle"
              onChange={e => {
                const target = article.current?.querySelectorAll("h2, h3")[Number(e.target.value)];
                if (target instanceof HTMLElement) {
                  target.style.scrollMarginTop = `${(e.currentTarget.parentElement?.offsetHeight || 44) + 8}px`;
                  target.scrollIntoView({ block: "start" });
                  target.style.removeProperty("scroll-margin-top");
                }
              }}>
              <option disabled value="">章节 {headings.length}</option>
              {headings.map((heading, index) => <option key={index} value={index}>{index + 1}. {heading}</option>)}
            </select>
          )}
          {notice && <p role="status" className="w-full px-1 pb-1 text-xs leading-5 text-ink-2">{notice}</p>}
          {manual && <textarea readOnly aria-label="手动复制正文或摘要" value={manual} rows={4} onFocus={e => e.target.select()}
            className="w-full rounded-lg border border-line bg-surface p-3 text-sm text-ink" />}
        </div>
      )}
      {controls && covers.map(image => image.src && (
        <div key={image.id} className="flex flex-wrap items-center gap-1 rounded-lg bg-subtle p-2 text-xs text-ink-2">
          <img src={image.src} alt={image.name} className="mr-1 h-10 w-20 rounded object-contain" />
          <span className="mr-auto">独立封面 · 不含在正文中</span>
          <button className={action + " text-accent-fg"} type="button" onClick={async () => {
            try { await copyImage(image.src); setNotice("已复制封面图片"); }
            catch { setNotice("请先下载封面再上传。"); }
          }}><Copy size={14} />复制封面</button>
          <a className={action} href={image.src} download={imageFilename(image)}><Download size={14} />下载封面</a>
        </div>
      ))}
      {empty ? <p className="text-sm text-ink-3">正文为空</p> : (
        // Keep theme overrides outside the copied article so published HTML retains platform colors.
        <div className="[&_h2]:scroll-mt-14 [&_h3]:scroll-mt-14 dark:[&_section]:!text-ink-2 dark:[&_h2]:!text-ink
          dark:[&_h3]:!text-ink dark:[&_strong]:!text-ink dark:[&_a]:!text-accent-fg dark:[&_blockquote]:!bg-subtle
          dark:[&_blockquote]:!text-ink-2 dark:[&_pre]:!bg-subtle">
          <ArticleSection articleRef={article} wechat={wechat} images={images} body={body} />
        </div>
      )}
    </div>
  );
});
