"use client";

import { useEffect, useState, type FormEvent } from "react";
import { notFound } from "next/navigation";
import { ArrowRight, Eye, EyeOff, Flame, LoaderCircle, ShieldCheck } from "lucide-react";
import { ThemeToggle } from "@/components/ThemeToggle";

const inputClass = "h-12 w-full rounded-[14px] border border-[#d3d9e9] bg-white/70 px-4 text-base text-ink outline-none transition placeholder:text-ink-3 focus:border-blue-500 focus:ring-4 focus:ring-blue-500/10 dark:border-white/15 dark:bg-black/20 sm:text-sm";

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
    <div className="fixed inset-0 flex flex-col overflow-y-auto bg-[linear-gradient(140deg,#3d5bc9_0%,#8298da_23%,#d9ddef_52%,#d3c9ed_77%,#9774dd_100%)] px-4 py-5 dark:bg-[linear-gradient(140deg,#223c88,#121b33_48%,#211f40_76%,#4b357d)] sm:px-10 sm:py-7">
      <div className="flex items-center justify-between gap-3">
        <div className="flex items-center gap-2.5 text-lg font-bold text-white">
          <span className="grid h-10 w-10 place-items-center rounded-[14px] border border-white/30 bg-white/15">
            <Flame size={23} aria-hidden="true" />
          </span>
          AI HOT
        </div>
        <ThemeToggle />
      </div>
      <section aria-labelledby="login-title" className="mx-auto my-auto w-full max-w-[448px] shrink-0 py-8 sm:pb-16">
        <div className="rounded-[28px] border border-white/85 bg-white/75 px-6 py-8 shadow-[0_24px_64px_rgba(48,50,114,0.17)] backdrop-blur-2xl dark:border-white/15 dark:bg-[#171d32]/85 sm:px-11 sm:py-12">
          <div className="mb-3 flex items-center gap-1.5 text-sm font-semibold text-blue-700 dark:text-blue-300">
            <ShieldCheck size={17} aria-hidden="true" />
            AI HOT 管理后台
          </div>
          <h1 id="login-title" className="mb-7 text-[26px] font-bold leading-snug text-ink">{activating ? "设置管理员密码" : "欢迎回来"}</h1>
          <form method="post" onSubmit={submit} className="space-y-5 text-sm">
            <label className="block space-y-2">
              <span className="font-semibold text-ink-2">管理员账号</span>
              <input name="username" autoComplete="username" readOnly value="admin" className={inputClass + " read-only:text-ink-2"} />
            </label>
            <div className="space-y-2">
              <label htmlFor="password" className="font-semibold text-ink-2">{activating ? "新密码" : "密码"}</label>
              <div className="relative">
                <input id="password" name="password" type={visible ? "text" : "password"}
                  autoComplete={activating ? "new-password" : "current-password"} required minLength={12} maxLength={128}
                  placeholder={activating ? "12 至 128 个字符" : "请输入密码"} className={inputClass + " pr-12"} />
                <button type="button" className="absolute inset-y-0 right-0 grid w-12 place-items-center rounded-[14px] text-ink-2 hover:text-ink"
                  onClick={() => setVisible(!visible)} title={visible ? "隐藏密码" : "显示密码"} aria-label={visible ? "隐藏密码" : "显示密码"}>
                  {visible ? <EyeOff size={17} /> : <Eye size={17} />}
                </button>
              </div>
            </div>
            {activating && (
              <label className="block space-y-2">
                <span className="font-semibold text-ink-2">确认密码</span>
                <input name="confirm" type="password" autoComplete="new-password" required minLength={12} maxLength={128} placeholder="请再次输入密码" className={inputClass} />
              </label>
            )}
            <label className="flex w-fit cursor-pointer items-center gap-2 text-ink-2">
              <input type="checkbox" name="remember" className="h-4 w-4 accent-blue-600" />
              在此设备记住登录 30 天
            </label>
            {error && <p role="alert" className="text-red-700 dark:text-red-400">{error}</p>}
            <button type="submit" disabled={busy}
              className="flex h-12 w-full items-center justify-center gap-2 rounded-[14px] bg-blue-600 font-semibold text-white shadow-[0_8px_22px_rgba(37,99,235,0.23)] transition hover:bg-blue-700 disabled:opacity-60">
              {activating ? "激活并登录" : "登录"}
              {busy ? <LoaderCircle size={16} className="animate-spin" /> : <ArrowRight size={16} />}
            </button>
          </form>
          {activating && <a className="mt-6 block border-t border-line pt-5 text-center text-sm font-semibold text-accent-fg hover:underline" href="/admin/login">已有密码，直接登录</a>}
        </div>
      </section>
    </div>
  );
}
