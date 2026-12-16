"use client";

import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { ArrowUpRight, Bookmark, Check, Copy, Flag, LoaderCircle, Rss, X } from "lucide-react";
import { type Kind, type MuseCatalog, type Resource, dateLabel, expiry, museRequest, outside, provenance, siteUrl } from "./catalog";
import s from "./muse.module.css";

export function Panel({ title, close, children }: { title: string; close: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      dialog.close();
      document.body.style.overflow = overflow;
    };
  }, []);
  return (
    <dialog ref={ref} className={s.panel} aria-labelledby="muse-panel-title"
      onCancel={e => { e.preventDefault(); close(); }}
      onClick={e => { if (e.target === ref.current) close(); }}>
      <div>
        <header className="flex items-center justify-between gap-3 border-b border-line px-5 py-4">
          <h2 className="text-lg font-bold" id="muse-panel-title">{title}</h2>
          <button className="tool-button" aria-label="关闭" onClick={close}><X size={18} /></button>
        </header>
        <div className="space-y-4 p-5">{children}</div>
      </div>
    </dialog>
  );
}

function CopyButton({ text, label }: { text: string; label: string }) {
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    if (!copied) return;
    const timer = setTimeout(() => setCopied(false), 2000);
    return () => clearTimeout(timer);
  }, [copied]);
  return (
    <button className={s.outline} onClick={async () => {
      try {
        await navigator.clipboard.writeText(text);
        setCopied(true);
      } catch {
        window.prompt("请手动复制", text);
      }
    }}>
      {copied ? <Check size={15} /> : <Copy size={15} />}
      {copied ? "已复制" : label}
    </button>
  );
}

type PanelProps = { data: MuseCatalog; close: () => void };

export function Details({ row, data, close, saved, toggle }: PanelProps & {
  row: Resource; saved: boolean; toggle: () => void;
}) {
  const [report, setReport] = useState(false);
  const [sent, setSent] = useState(false);
  const [error, setError] = useState("");
  const [sending, setSending] = useState(false);
  const url = row.url.startsWith("/") ? siteUrl(data.origin) + row.url : row.url;
  const prompt = row.prompt.replaceAll("{url}", url);
  const share = siteUrl(data.origin) + "/muse?item=" + row.id;

  async function submit(reason: string) {
    setSending(true);
    setError("");
    try {
      await museRequest("/reports", { id: row.id, reason });
      setSent(true);
    } catch (e) {
      setError(e instanceof Error ? e.message : "反馈未送达，请重试。");
    } finally {
      setSending(false);
    }
  }

  return (
    <Panel title={row.title} close={close}>
      <div className="flex flex-wrap items-center gap-2 text-xs text-ink-3">
        <span className={s.chip}>{provenance[row.origin]}</span>
        {[data.kinds[row.kind], ...row.tags].join(" · ")}
      </div>
      <p className="leading-6">{row.summary}</p>
      {row.archived && <p className={s.notice}>该 GitHub 仓库已归档，可能不再维护。</p>}
      {row.expires_at && <p className={s.notice}>展示至 {expiry(row.expires_at).replace(" 到期", "")}。实际名额以原帖为准。</p>}
      {prompt && (
        <div className="space-y-3 rounded-xl bg-subtle p-4">
          <p className="whitespace-pre-line break-words leading-6">{prompt}</p>
          <CopyButton label="复制任务" text={prompt} />
        </div>
      )}
      {row.guidance && <p className="text-[13px] leading-6 text-ink-2">{row.guidance}</p>}
      {row.origin === "community" && (
        <p className="text-xs leading-5 text-ink-3">第三方内容，本站未验证运行效果。使用前请核对维护者、授权范围和费用。</p>
      )}
      <dl className="grid grid-cols-[auto_1fr] gap-x-5 gap-y-2 border-y border-line py-4 text-[13px]">
        <dt>来源</dt>
        <dd className="break-all text-ink-2">{row.repo || new URL(url).hostname}</dd>
        {row.published_at && <><dt>{row.kind === "news" ? "发布" : "收录"}</dt><dd>{dateLabel(row.published_at)}</dd></>}
        {row.pushed_at && <><dt>最近推送</dt><dd>{dateLabel(row.pushed_at)}</dd></>}
        {row.stars !== null && row.checked_at && <><dt>GitHub</dt><dd>{row.stars} Stars · 采集于 {dateLabel(row.checked_at)}</dd></>}
      </dl>
      <div className="flex flex-wrap gap-2">
        <a className={s.primary} href={prompt ? "https://muse.ai/" : url} {...outside}>
          {prompt ? "打开 Muse" : row.repo ? "查看仓库" : row.kind === "invite" ? "查看邀请原帖" : "前往来源"} <ArrowUpRight size={15} />
        </a>
        <button className={s.outline} aria-pressed={saved} onClick={toggle}><Bookmark size={15} fill={saved ? "currentColor" : "none"} />{saved ? "已收藏" : "收藏"}</button>
        <CopyButton label="分享链接" text={share} />
      </div>
      {sent ? <p role="status">感谢反馈，编辑将核实这条资源。</p> : (
        <div className="text-ink-3">
          <button className="inline-flex items-center gap-1.5 text-xs" aria-expanded={report} onClick={() => setReport(!report)}>
            <Flag size={13} />反馈问题
          </button>
          {report && <div className="mt-2 flex flex-wrap gap-2">
            {Object.entries({ expired: "链接或邀请失效", inaccurate: "信息有误", unsafe: "存在风险" }).map(([id, label]) =>
              <button key={id} className={s.outline} disabled={sending} onClick={() => submit(id)}>{label}</button>
            )}
          </div>}
          {error && <p role="alert" className="mt-2 text-rose-600">{error}</p>}
        </div>
      )}
    </Panel>
  );
}

export function SubmitForm({ data, close, initialKind }: PanelProps & { initialKind: Kind }) {
  const [kind, setKind] = useState(initialKind);
  const [error, setError] = useState("");
  const [sent, setSent] = useState(false);
  const [pending, setPending] = useState(false);
  const invitation = kind === "invite";

  async function send(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (pending) return;
    const fields = Object.fromEntries(new FormData(e.currentTarget));
    setPending(true);
    setError("");
    try {
      await museRequest("/submissions", { ...fields, kind, hours: Number(fields.hours || 24) });
      setSent(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "提交失败，请重试。");
    } finally {
      setPending(false);
    }
  }
  return (
    <Panel title={invitation ? "分享邀请信息" : "提交资源"} close={close}>
      {sent ? (
        <div role="status" className="space-y-4">
          <p className="font-semibold">已进入审核队列</p>
          <p className="text-sm text-ink-2">编辑核实后才会公开。{invitation && "过期的邀请将自动隐藏。"}</p>
          <button className={s.primary} onClick={close}>完成</button>
        </div>
      ) : (
        <form className="space-y-4" onSubmit={send}>
          <label className={s.label}>分类
            <select className={s.input} value={kind} onChange={e => { setError(""); setKind(e.target.value as Kind); }}>
              {Object.entries(data.kinds).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
            </select>
          </label>
          {invitation ? <div className={s.notice}>仅收录 X、Telegram、Reddit 的公开原帖和 Muse 官方博客公告。请勿提交私人邀请码、付费交易或个人联系方式。</div> :
            <label className={s.label}>资源名称<input name="title" className={s.input} required minLength={2} maxLength={96} placeholder="项目或工具名称" /></label>}
          <label className={s.label}>{invitation ? "公开原帖链接" : "来源链接"}
            <input name="url" className={s.input} type="url" pattern="https://.+" required maxLength={640} placeholder="https://" />
          </label>
          {invitation ? <label className={s.label}>从提交时起展示
            <select name="hours" className={s.input} defaultValue="24">
              {[6, 24, 48, 72].map(h => <option key={h} value={h}>{h} 小时</option>)}
            </select>
          </label> :
            <label className={s.label}>一句话简介<input name="summary" className={s.input} required minLength={5} maxLength={420} placeholder="能做什么、适合谁、有哪些限制" /></label>}
          <p className="text-xs leading-5 text-ink-3">请只填写可公开的信息。邀请分享请选“邀请”分类。链接会去除查询参数和锚点，内容审核后展示。</p>
          {error && <p role="alert" className="text-rose-600 dark:text-rose-400">{error}</p>}
          <button disabled={pending} className={s.primary} type="submit">
            {pending && <LoaderCircle className="animate-spin" size={14} />}提交审核
          </button>
        </form>
      )}
    </Panel>
  );
}

export function Subscribe({ data, close, initialKind }: PanelProps & { initialKind: string }) {
  const [kind, setKind] = useState(initialKind in data.kinds ? initialKind : "");
  const url = siteUrl(data.origin) + "/api/muse/rss.xml" + (kind ? "?kind=" + kind : "");
  return (
    <Panel title="订阅 Muse 更新" close={close}>
      <label className={s.label}>RSS 订阅范围
        <select className={s.input} value={kind} onChange={e => setKind(e.target.value)}>
          <option value="">全部资源</option>
          {Object.entries(data.kinds).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
        </select>
      </label>
      <p className="text-sm text-ink-2">将地址添加到 RSS 阅读器。订阅源只显示审核通过且未过期的条目。</p>
      <code className="block break-all rounded-lg bg-subtle p-3 text-xs">{url}</code>
      <div className="flex flex-wrap gap-2">
        <CopyButton label="复制订阅地址" text={url} />
        <a className={s.primary} href={url} {...outside}><Rss size={14} />查看 RSS</a>
      </div>
    </Panel>
  );
}
