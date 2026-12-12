"use client";

import { useEffect, useState } from "react";
import { Monitor, Moon, Sun } from "lucide-react";
import { applyTheme, getThemePref, THEME_EVENT, type ThemePref } from "@/lib/theme";

const OPTIONS: { id: ThemePref; label: string; icon: typeof Sun }[] = [
  { id: "light", label: "浅色", icon: Sun },
  { id: "dark", label: "暗色", icon: Moon },
  { id: "system", label: "自动", icon: Monitor },
];

export function ThemeToggle() {
  const [pref, setPref] = useState<ThemePref>("system");
  const [mounted, setMounted] = useState(false);

  useEffect(() => {
    setMounted(true);
    const initial = getThemePref();
    setPref(initial);
    applyTheme(initial);

    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const onMediaChange = () => {
      if (getThemePref() === "system") applyTheme("system");
    };
    const onThemeEvent = (ev: Event) => {
      const detail = (ev as CustomEvent<{ pref?: ThemePref }>).detail;
      if (detail?.pref) setPref(detail.pref);
    };

    mq.addEventListener("change", onMediaChange);
    window.addEventListener(THEME_EVENT, onThemeEvent);
    return () => {
      mq.removeEventListener("change", onMediaChange);
      window.removeEventListener(THEME_EVENT, onThemeEvent);
    };
  }, []);

  function select(next: ThemePref) {
    setPref(next);
    applyTheme(next);
  }

  return (
    <div
      className="inline-flex items-center rounded-lg border border-line bg-subtle p-0.5"
      role="group"
      aria-label="切换明暗主题"
    >
      {OPTIONS.map(({ id, label, icon: Icon }) => {
        const active = mounted && pref === id;
        return (
          <button
            key={id}
            type="button"
            onClick={() => select(id)}
            title={`切换为${label}模式`}
            className={`inline-flex items-center gap-1 rounded-md px-2 py-1 text-[11px] font-medium transition ${
              active
                ? "bg-surface text-accent-fg shadow-card"
                : "text-ink-3 hover:text-ink"
            }`}
          >
            <Icon className="h-3.5 w-3.5" />
            <span className="hidden sm:inline">{label}</span>
          </button>
        );
      })}
    </div>
  );
}
