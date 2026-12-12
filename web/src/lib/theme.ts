export type ThemePref = "light" | "dark" | "system";
export type ThemeResolved = "light" | "dark";

export const THEME_STORAGE_KEY = "aihot.theme";
export const THEME_EVENT = "aihot-theme-change";

export function getThemePref(): ThemePref {
  if (typeof window === "undefined") return "system";
  try {
    const raw = window.localStorage.getItem(THEME_STORAGE_KEY);
    if (raw === "light" || raw === "dark" || raw === "system") return raw;
  } catch {
    /* ignore */
  }
  return "system";
}

export function resolveTheme(pref: ThemePref): ThemeResolved {
  if (pref === "system") {
    if (typeof window !== "undefined" && window.matchMedia("(prefers-color-scheme: dark)").matches) {
      return "dark";
    }
    return "light";
  }
  return pref;
}

export function applyTheme(pref: ThemePref): ThemeResolved {
  const resolved = resolveTheme(pref);
  if (typeof document !== "undefined") {
    const root = document.documentElement;
    root.setAttribute("data-theme", resolved);
    root.setAttribute("data-theme-pref", pref);
    root.classList.toggle("dark", resolved === "dark");
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, pref);
    } catch {
      /* ignore */
    }
    window.dispatchEvent(new CustomEvent(THEME_EVENT, { detail: { pref, resolved } }));
  }
  return resolved;
}

// Inline pre-paint script to eliminate light/dark flash on SSR hydration
export const THEME_INIT_SCRIPT = `(function(){try{var k='${THEME_STORAGE_KEY}';var p=localStorage.getItem(k);if(p!=='light'&&p!=='dark'&&p!=='system'){p='system';}var r=p==='system'?(window.matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light'):p;var d=document.documentElement;d.setAttribute('data-theme',r);d.setAttribute('data-theme-pref',p);if(r==='dark'){d.classList.add('dark');}else{d.classList.remove('dark');}}catch(e){}})();`;
