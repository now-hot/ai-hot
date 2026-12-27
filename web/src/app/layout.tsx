import type { Metadata } from "next";
import "./globals.css";
import { Navbar } from "@/components/Navbar";
import { PageNavigation } from "@/components/PageNavigation";
import { PersonalAIProvider } from "@/components/PersonalAI";
import { DEFAULT_OG_IMAGE_URL, SITE_NAME, SITE_ORIGIN } from "@/lib/seo";
import { THEME_INIT_SCRIPT } from "@/lib/theme";

export const metadata: Metadata = {
  metadataBase: new URL(SITE_ORIGIN),
  title: {
    default: `${SITE_NAME} | AI 行业情报`,
    template: `%s | ${SITE_NAME}`,
  },
  description: "追踪 AI 行业新闻、一手 X 速递、开源项目与社区讨论，阅读多源核验报道与每日简报。",
  openGraph: {
    title: `${SITE_NAME} | AI 行业事件情报引擎`,
    description: "多源事实追踪、可信度分级、AI 速递与结构化每日简报。",
    url: SITE_ORIGIN,
    siteName: SITE_NAME,
    locale: "zh_CN",
    type: "website",
    images: [{ url: DEFAULT_OG_IMAGE_URL, width: 1200, height: 630, alt: `${SITE_NAME} AI Intelligence` }],
  },
  twitter: {
    card: "summary_large_image",
    title: `${SITE_NAME} | AI 行业事件情报引擎`,
    description: "多源事实追踪、可信度分级、AI 速递与结构化每日简报。",
    site: "@nowXono",
    images: [DEFAULT_OG_IMAGE_URL],
  },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-CN" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_INIT_SCRIPT }} />
      </head>
      <body className="min-h-screen bg-canvas text-ink">
        <PersonalAIProvider>
          <PageNavigation header={<Navbar />}>{children}</PageNavigation>
        </PersonalAIProvider>
      </body>
    </html>
  );
}
