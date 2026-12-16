"use client";

import { useEffect, useState } from "react";
import { ArrowUpRight } from "lucide-react";
import { Panel } from "./MusePanels";
import { type MuseCatalog, type Resource, expiry, dateLabel, museRequest, outside } from "./catalog";
import s from "./muse.module.css";

const tabs = { pending: "待审核", reported: "收到反馈", published: "已公开", hidden: "已隐藏" };
const reasons = { expired: "已失效", inaccurate: "内容有误", unsafe: "存在风险" };
const channels = { reader: "用户投稿", blog: "官方博客", github: "GitHub 发现", social: "社区发现", catalog: "编辑收录" };
interface Row extends Resource {
  status: "pending" | "published" | "hidden" | "rejected";
  version: number;
  channel: keyof typeof channels;
  report: keyof typeof reasons | null;
  created_at: string;
}

export default function Review({ data, close, refresh }: { data: MuseCatalog; close: () => void; refresh: () => Promise<void> }) {
  const [state, setState] = useState("pending");
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<{ items: Row[]; more: boolean }>();
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  const [pending, setPending] = useState(false);

  useEffect(() => {
    let active = true;
    setPage(undefined);
    setError("");
    museRequest<{ items: Row[]; more: boolean }>(`/moderation?state=${state}&offset=${offset}`)
      .then(result => { if (active) setPage(result); })
      .catch(() => { if (active) setError("无法获取队列，请确认管理权限并重试。"); });
    return () => { active = false; };
  }, [state, offset, revision]);

  async function decide(row: Row, action: string, form?: HTMLFormElement) {
    if (pending) return;
    setPending(true);
    setError("");
    try {
      const edits = form ? Object.fromEntries(new FormData(form)) : {};
      await museRequest("/moderation/" + row.id, { action, version: row.version, ...edits });
      setRevision(r => r + 1);
      await refresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : "操作失败，请重试。");
    } finally {
      setPending(false);
    }
  }

  return (
    <Panel title="资源审核" close={close}>
      <div className={s.tabs}>
        {Object.entries(tabs).map(([id, label]) =>
          <button key={id} aria-pressed={state === id} onClick={() => { setState(id); setOffset(0); }}>{label}</button>)}
      </div>
      {error && <p role="alert" className={s.notice}>{error} <button onClick={() => setRevision(r => r+1)}>刷新</button></p>}
      {!page && !error && <p role="status">加载中…</p>}
      {page && !page.items.length && <p className="py-5 text-center text-ink-3">当前队列为空</p>}
      {page?.items.map(row => (
        <form className="space-y-3 border-b border-line pb-4" key={row.id} onSubmit={e => {
          e.preventDefault();
          decide(row, "publish", e.currentTarget);
        }}>
          <p className="text-xs text-ink-3">{channels[row.channel]} · {data.kinds[row.kind]} · {dateLabel(row.created_at)}
            {row.expires_at && " · " + expiry(row.expires_at)}
          </p>
          {row.report && <p className={s.notice}>用户反馈 · {reasons[row.report]}</p>}
          {row.kind !== "invite" && row.status === "pending" ? <>
            <input className={s.input} name="title" aria-label="审核标题" defaultValue={row.title} required minLength={2} maxLength={96} />
            <input className={s.input} name="summary" aria-label="审核简介" defaultValue={row.summary} required minLength={5} maxLength={420} />
          </> : <p className="font-semibold">{row.title}</p>}
          <a className="block break-all text-xs text-accent-fg" href={row.url} {...outside}>{row.url} <ArrowUpRight size={13} className="inline" /></a>
          <div className="flex gap-2">
            {row.status !== "published" && <button type="submit" disabled={pending} className={s.primary}>{row.status === "pending" ? "通过审核" : "重新上架"}</button>}
            {row.status === "pending" && <button type="button" disabled={pending} className={s.outline} onClick={() => decide(row, "reject")}>驳回</button>}
            {row.status === "published" && <button type="button" disabled={pending} className={s.outline} onClick={() => decide(row, "hide")}>下架</button>}
            {row.report && <button type="button" disabled={pending} className={s.outline} onClick={() => decide(row, "dismiss")}>核实无误</button>}
          </div>
        </form>
      ))}
      <div className="flex justify-between gap-2">
        {offset > 0 && <button className={s.outline} onClick={() => setOffset(offset - 25)}>上一页</button>}
        {page?.more && <button className={s.outline} onClick={() => setOffset(offset + 25)}>下一页</button>}
      </div>
    </Panel>
  );
}
