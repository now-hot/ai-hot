import { ImageResponse } from "next/og";

export const runtime = "nodejs";
export const size = { width: 1200, height: 630 };
export const contentType = "image/png";
export const alt = "AI HOT — Real-Time AI Industry Event Intelligence";

export default function OpenGraphImage() {
  return new ImageResponse(
    (
      <div
        style={{
          width: "100%",
          height: "100%",
          display: "flex",
          flexDirection: "column",
          justifyContent: "space-between",
          padding: "56px 68px",
          background: "linear-gradient(135deg, #090e1c 0%, #111c38 55%, #1e1b4b 100%)",
          color: "#f8fafc",
          fontFamily: "sans-serif",
        }}
      >
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
          <div
            style={{
              display: "flex",
              alignItems: "center",
              gap: "14px",
              fontSize: "26px",
              fontWeight: 700,
              color: "#38bdf8",
              letterSpacing: "0.04em",
            }}
          >
            <span>AI HOT</span>
            <span style={{ color: "#64748b" }}>·</span>
            <span style={{ color: "#e2e8f0", fontWeight: 500 }}>INDUSTRY INTELLIGENCE</span>
          </div>
          <div
            style={{
              display: "flex",
              padding: "8px 18px",
              borderRadius: "999px",
              border: "1px solid rgba(56, 189, 248, 0.35)",
              background: "rgba(56, 189, 248, 0.12)",
              color: "#7dd3fc",
              fontSize: "20px",
              fontWeight: 600,
            }}
          >
            MULTI-SOURCE VERIFIED
          </div>
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: "22px" }}>
          <div style={{ fontSize: "64px", fontWeight: 700, lineHeight: 1.12, color: "#ffffff" }}>
            Track Every Shift in AI
          </div>
          <div style={{ fontSize: "28px", lineHeight: 1.45, color: "#cbd5e1", maxWidth: "960px" }}>
            First-hand X Express timeline, multi-source event clustering, credibility grading,
            and structured daily briefs for builders, creators, and researchers.
          </div>
        </div>

        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            borderTop: "1px solid rgba(148, 163, 184, 0.25)",
            paddingTop: "24px",
            fontSize: "22px",
            color: "#94a3b8",
          }}
        >
          <span>News · Creator · Research Profiles · MCP & Agent API</span>
          <span style={{ color: "#f8fafc", fontWeight: 600 }}>aihot.toolscc.xyz · @nowXono</span>
        </div>
      </div>
    ),
    { ...size }
  );
}
