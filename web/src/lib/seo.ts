import type { Metadata } from "next";

export const SITE_NAME = process.env.NEXT_PUBLIC_SITE_NAME || "AI HOT";
export const SITE_ORIGIN = (
  process.env.NEXT_PUBLIC_SITE_ORIGIN ||
  process.env.AIHOT_PUBLIC_ORIGIN ||
  "https://aihot.toolscc.xyz"
).replace(/\/+$/, "");

export function canonicalUrl(path: string): string {
  const clean = path.startsWith("/") ? path : `/${path}`;
  return `${SITE_ORIGIN}${clean}`;
}

export const DEFAULT_OG_IMAGE_URL = canonicalUrl("/opengraph-image");

export function buildPageMetadata({
  title,
  description,
  path,
  type = "website",
  publishedTime,
  ogImagePath = "/opengraph-image",
}: {
  title: string;
  description: string;
  path: string;
  type?: "website" | "article";
  publishedTime?: string;
  ogImagePath?: string;
}): Metadata {
  const url = canonicalUrl(path);
  const imageUrl = canonicalUrl(ogImagePath);
  const safeDesc = description.replace(/\s+/g, " ").trim().slice(0, 180);
  return {
    title,
    description: safeDesc,
    alternates: {
      canonical: url,
    },
    openGraph: {
      title,
      description: safeDesc,
      url,
      siteName: SITE_NAME,
      locale: "zh_CN",
      type,
      images: [
        {
          url: imageUrl,
          width: 1200,
          height: 630,
          alt: title,
        },
      ],
      ...(publishedTime ? { publishedTime } : {}),
    },
    twitter: {
      card: "summary_large_image",
      title,
      description: safeDesc,
      site: "@nowXono",
      images: [imageUrl],
    },
  };
}

export function safeJsonLd(payload: Record<string, unknown>): string {
  return JSON.stringify(payload).replace(/</g, "\\u003c");
}
