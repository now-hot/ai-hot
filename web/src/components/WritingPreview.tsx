"use client";

import dynamic from "next/dynamic";
import { memo } from "react";
import { PageLink } from "@/components/PageNavigation";

const Markdown = dynamic(() => import("react-markdown"), {
  loading: () => <div role="status" className="py-8 text-sm text-ink-3">正在排版…</div>,
});

// Personal drafts and third-party articles are untrusted. Never load remote media.
export const WritingPreview = memo(function WritingPreview({ content, digest = false }: {
  content: string;
  digest?: boolean;
}) {
  return (
    <article className={`space-y-3 text-[15px] leading-[1.9] text-ink-2 [overflow-wrap:anywhere]
      [&_a]:text-accent-fg [&_a:hover]:underline
      [&_blockquote]:border-l-2 [&_blockquote]:border-accent/40 [&_blockquote]:pl-4 [&_blockquote]:text-[13px]
      [&_strong]:font-semibold [&_strong]:text-ink [&_p]:whitespace-pre-line
      [&_code]:rounded [&_code]:bg-subtle [&_code]:px-1 [&_code]:text-[13px] [&_code]:text-ink
      [&_pre]:overflow-x-auto [&_pre]:rounded-lg [&_pre]:bg-subtle [&_pre]:p-3
      [&_ol]:list-decimal [&_ol]:pl-5 [&_li]:my-1.5 [&_li]:marker:text-accent-fg
      [&_h4]:font-semibold [&_h4]:text-ink [&_hr]:border-line
      ${digest ? "[&_h3+ul]:list-none [&_h3+ul]:pl-0 [&_h3+ul>li:first-child]:text-[13px]" : ""}`}>
      <Markdown
        skipHtml
        disallowedElements={["img"]}
        components={{
          h1: ({ children }) => <h2 className="text-xl font-bold text-ink">{children}</h2>,
          h2: ({ node, children }) => (
            <h2 id={`section-${node?.position?.start.line}`} className="scroll-mt-32 pt-3 text-lg font-bold text-ink">{children}</h2>
          ),
          h3: ({ node, children }) => (
            <h3 id={`section-${node?.position?.start.line}`} className="scroll-mt-32 border-t border-line pt-5 text-base font-semibold leading-7 text-ink">{children}</h3>
          ),
          ul: ({ children }) => <ul className="list-disc pl-5">{children}</ul>,
          a: ({ href, children }) => {
            if (digest && href && /^\/events\/[a-f0-9-]{36}$/i.test(href)) {
              return <PageLink href={href} prefetch={false}>{children}</PageLink>;
            }
            return href && /^https?:\/\//i.test(href)
              ? <a href={href} target="_blank" rel="noreferrer noopener">{children}</a>
              : <span>{children}</span>;
          },
        }}
      >
        {content}
      </Markdown>
    </article>
  );
});
