import type { Metadata } from "next";
import "./globals.css";
import { Navbar } from "@/components/Navbar";
import { PageNavigation } from "@/components/PageNavigation";
import { PersonalAIProvider } from "@/components/PersonalAI";
import { THEME_INIT_SCRIPT } from "@/lib/theme";

export const metadata: Metadata = {
  title: "AI HOT | AI 行业情报",
  description: "追踪 AI 行业新闻、开源项目与社区讨论，阅读多源报道和每日简报。",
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
