"use client";

import { useState } from "react";
import { resolveAvatarUrl, sourceAvatarMeta } from "@/lib/api";

const SIZE_CLASSES = {
  xs: "h-6 w-6 text-[10px]",
  sm: "h-8 w-8 text-xs",
  md: "h-10 w-10 text-sm",
} as const;

export function AuthorAvatar({
  src,
  name,
  size = "md",
  className = "",
}: {
  src?: string | null;
  name: string;
  size?: keyof typeof SIZE_CLASSES;
  className?: string;
}) {
  const proxiedSrc = resolveAvatarUrl(src);
  const [failedSrc, setFailedSrc] = useState<string | null>(null);
  const sizeClass = SIZE_CLASSES[size];

  if (proxiedSrc && failedSrc !== proxiedSrc) {
    return (
      <img
        src={proxiedSrc}
        alt=""
        loading="lazy"
        decoding="async"
        referrerPolicy="no-referrer"
        onError={() => setFailedSrc(proxiedSrc)}
        className={`${sizeClass} shrink-0 rounded-full border border-line bg-subtle object-cover ${className}`}
      />
    );
  }

  const avatar = sourceAvatarMeta(name);
  return (
    <div
      aria-hidden="true"
      className={`grid ${sizeClass} shrink-0 place-items-center rounded-full border font-bold ${avatar.toneClass} ${className}`}
    >
      {avatar.initial}
    </div>
  );
}
