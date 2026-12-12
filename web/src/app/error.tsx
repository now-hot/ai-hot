"use client";

export default function GlobalError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  return (
    <div className="mx-auto my-12 max-w-lg rounded-2xl border border-rose-300 bg-rose-50 p-6 text-center dark:border-rose-500/30 dark:bg-rose-500/10">
      <h2 className="text-base font-semibold text-rose-700 dark:text-rose-300">页面加载出现异常</h2>
      <p className="mt-2 text-xs text-ink-2">{error.message || "无法连接 AI HOT 后端服务"}</p>
      <button
        type="button"
        onClick={reset}
        className="mt-4 rounded-lg border border-line bg-surface px-4 py-2 text-xs font-medium text-ink hover:bg-subtle"
      >
        重新加载
      </button>
    </div>
  );
}
