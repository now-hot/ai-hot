import type { Metadata } from "next";
import "./globals.css";
import { Navbar } from "@/components/Navbar";
import { THEME_INIT_SCRIPT } from "@/lib/theme";

export const metadata: Metadata = {
  title: "AI HOT — AI 行业深度情报、开源深挖与观点热议工作台",
  description: "暖纸/暗曜双主题分屏情报台 · 深度全文中文化 · GitHub 开源项目拆解 · 多立场社区热评 · 实体知识图谱 · 双向知拾 MCP",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-CN" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_INIT_SCRIPT }} />
      </head>
      <body className="min-h-screen bg-canvas text-ink">
        <Navbar />
        <main className="mx-auto max-w-[1440px] px-4 py-5 sm:px-6">{children}</main>
      </body>
    </html>
  );
}
