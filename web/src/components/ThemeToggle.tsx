"use client";

import { useEffect, useRef, useState } from "react";
import { Monitor, Moon, Sun } from "lucide-react";
import { applyTheme, getThemePref, THEME_EVENT, type ThemePref } from "@/lib/theme";

const OPTIONS: { id: ThemePref; label: string; icon: typeof Sun }[] = [
  { id: "light", label: "浅色", icon: Sun },
  { id: "dark", label: "暗色", icon: Moon },
  { id: "system", label: "自动", icon: Monitor },
];

export function ThemeToggle() {
  const [pref, setPref] = useState<ThemePref>("system");
  const menu = useRef<HTMLDetailsElement>(null);
  const Icon = OPTIONS.find((o) => o.id === pref)?.icon ?? Monitor;

  useEffect(() => {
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
    if (menu.current) menu.current.open = false;
  }

  return (
    <details ref={menu} className="relative" onBlur={(ev) => {
      if (!ev.currentTarget.contains(ev.relatedTarget)) ev.currentTarget.open = false;
    }} onKeyDown={(ev) => {
      if (ev.key === "Escape") ev.currentTarget.open = false;
    }}>
      <summary className="tool-button cursor-pointer list-none [&::-webkit-details-marker]:hidden" title="切换主题" aria-label="切换主题">
        <Icon size={18} />
      </summary>
      <div className="absolute right-0 top-11 z-50 w-32 rounded-lg border border-line bg-surface p-1 shadow-elevated">
        {OPTIONS.map(({ id, label, icon: OptionIcon }) => (
          <button type="button" key={id} aria-pressed={id === pref} onClick={() => select(id)}
            className={`flex h-9 w-full items-center gap-3 rounded-md px-3 text-sm ${id === pref ? "bg-accent-soft text-accent-fg" : "text-ink-2 hover:bg-subtle"}`}>
            <OptionIcon size={16} />{label}
          </button>
        ))}
      </div>
    </details>
  );
}
