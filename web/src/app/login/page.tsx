"use client";

import { useEffect, useState, type FormEvent } from "react";
import { notFound } from "next/navigation";
import { ArrowRight, Eye, EyeOff, LoaderCircle } from "lucide-react";

const inputClass = "h-11 w-full rounded-lg border border-line-strong bg-surface px-3 text-base outline-none focus:border-accent focus:ring-2 focus:ring-accent-soft";

export default function LoginPage() {
  const [token, setToken] = useState<string | null>(null);
  const [visible, setVisible] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    const activation = new URLSearchParams(window.location.hash.slice(1)).get("activate");
    if (activation !== null) {
      window.history.replaceState(window.history.state, "", window.location.pathname);
    }
    // A second effect pass must not discard the token after the fragment is cleared.
    setToken((current) => current ?? activation ?? "");
  }, []);

  if (process.env.NEXT_PUBLIC_ADMIN_MODE !== "true") notFound();
  if (token === null) return null;
  const activating = !!token;

  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (busy) return;
    const fields = new FormData(e.currentTarget);
    const password = String(fields.get("password") ?? "");
    if (activating && password !== fields.get("confirm")) {
      setError("两次输入的密码不一致。");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const res = await fetch(activating ? "/admin/auth/activate" : "/admin/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username: "admin",
          password,
          remember: fields.has("remember"),
          ...(activating ? { token } : {}),
        }),
      });
      if (res.status === 204) {
        window.location.replace("/admin");
        return;
      }
      if (res.status === 429) setError("尝试次数过多，请稍后再试。");
      else if (res.status === 401) setError("密码不正确，请重新输入。");
      else if (res.status === 409) setError("账号已经激活，请使用已有密码登录。");
      else if (res.status === 403 && activating) setError("激活链接无效或已过期。");
      else if (res.status === 422) setError("密码长度应为 12 至 128 个字符。");
      else setError("暂时无法登录，请稍后再试。");
    } catch {
      setError("无法连接服务器，请检查网络。");
    }
    setBusy(false);
  }

  return (
    <div className="flex min-h-[calc(100dvh-2.5rem)] items-center justify-center py-6">
      <section className="w-full max-w-sm">
        <div className="flex items-center gap-2.5 font-editorial text-lg font-bold">
          <span className="grid h-8 w-8 place-items-center rounded-lg bg-accent text-sm text-white">热</span>
          AI HOT
        </div>
        <h1 className="mb-6 mt-8 text-2xl font-semibold">{activating ? "设置管理员密码" : "管理员登录"}</h1>
        <form method="post" onSubmit={submit} className="space-y-5 text-sm">
          <label className="block space-y-2">
            <span className="font-medium">账号</span>
            <input name="username" autoComplete="username" readOnly value="admin" className={inputClass + " text-ink-2"} />
          </label>
          <div className="space-y-2">
            <label htmlFor="password" className="font-medium">{activating ? "新密码" : "密码"}</label>
            <div className="relative">
              <input id="password" name="password" type={visible ? "text" : "password"}
                autoComplete={activating ? "new-password" : "current-password"} required minLength={12} maxLength={128}
                placeholder={activating ? "12 至 128 个字符" : undefined} className={inputClass + " pr-12"} />
              <button type="button" className="absolute inset-y-0 right-0 grid w-11 place-items-center text-ink-2 hover:text-ink"
                onClick={() => setVisible(!visible)} title={visible ? "隐藏密码" : "显示密码"} aria-label={visible ? "隐藏密码" : "显示密码"}>
                {visible ? <EyeOff size={17} /> : <Eye size={17} />}
              </button>
            </div>
          </div>
          {activating && (
            <label className="block space-y-2">
              <span className="font-medium">确认密码</span>
              <input name="confirm" type="password" autoComplete="new-password" required minLength={12} maxLength={128} className={inputClass} />
            </label>
          )}
          <label className="flex w-fit items-center gap-2 text-ink-2">
            <input type="checkbox" name="remember" className="h-4 w-4 accent-accent" />
            在此设备记住登录 30 天
          </label>
          {error && <p role="alert" className="text-red-700 dark:text-red-400">{error}</p>}
          <button type="submit" disabled={busy}
            className="flex h-11 w-full items-center justify-center gap-2 rounded-lg bg-accent font-semibold text-white transition hover:opacity-90 disabled:opacity-60 dark:text-canvas">
            {activating ? "激活并登录" : "登录"}
            {busy ? <LoaderCircle size={16} className="animate-spin" /> : <ArrowRight size={16} />}
          </button>
        </form>
        {activating && <a className="mt-5 block text-center text-sm text-accent-fg hover:underline" href="/admin/login">已有密码，直接登录</a>}
      </section>
    </div>
  );
}
