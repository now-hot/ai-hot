import { ImageResponse } from "next/og";
import { serverFetchJson } from "@/lib/serverApi";
import type { EventDetail } from "@/lib/types";

export const runtime = "nodejs";
export const dynamic = "force-dynamic";
export const size = { width: 1200, height: 630 };
export const contentType = "image/png";
export const alt = "AI HOT Event Card";

const CRED_EN: Record<string, { label: string; color: string }> = {
  official_confirmed: { label: "OFFICIAL CONFIRMED", color: "#34d399" },
  code_verified: { label: "CODE / MODEL VERIFIED", color: "#38bdf8" },
  multi_source: { label: "MULTI-SOURCE", color: "#a78bfa" },
  community_buzz: { label: "COMMUNITY BUZZ", color: "#fbbf24" },
  unverified: { label: "TRACKING", color: "#94a3b8" },
};

const CAT_EN: Record<string, string> = {
  model_release: "MODEL RELEASE",
  ai_coding: "AI CODING",
  agent: "AGENT & WORKFLOW",
  opensource: "OPEN SOURCE",
  research: "RESEARCH",
  product: "PRODUCT & API",
  funding: "FUNDING",
  policy: "POLICY & SAFETY",
  industry: "INDUSTRY",
};

function sanitizeLatin(raw: string, maxLen: number): string {
  // Next/OG bundles Noto Sans Latin by default; strip non-Latin characters so cards never render tofu boxes.
  const cleaned = (raw || "")
    .replace(/[^\x20-\x7E\u00A0-\u024F\u2010-\u2027]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
  if (!cleaned) return "";
  return cleaned.length > maxLen ? `${cleaned.slice(0, maxLen - 1)}...` : cleaned;
}

export default async function EventOpenGraphImage({
  params,
}: {
  params: Promise<{ id: string }>;
}) {
  const { id } = await params;
  const event = await serverFetchJson<EventDetail>(`/api/events/${encodeURIComponent(id)}`);

  const cred = CRED_EN[event?.credibility_status || ""] || CRED_EN.unverified;
  const cat = CAT_EN[event?.category || ""] || "AI INTELLIGENCE";
  const entities = (event?.entities_json || [])
    .map((e) => sanitizeLatin(e, 24))
    .filter(Boolean)
    .slice(0, 5);
  const sources = (event?.source_names || [])
    .map((s) => sanitizeLatin(s, 28))
    .filter(Boolean)
    .slice(0, 3);

  const latinTitle = sanitizeLatin(event?.title || "", 120);
  const headline =
    latinTitle.length >= 12
      ? latinTitle
      : entities.length > 0
        ? `${entities.slice(0, 3).join(" / ")} — ${cat} Update`
        : `AI HOT · ${cat} Intelligence Brief`;

  const latinSummary = sanitizeLatin(event?.summary || "", 190);
  const subline =
    latinSummary.length >= 24 && latinSummary.toLowerCase() !== headline.toLowerCase()
      ? latinSummary
      : `Tracked across ${event?.source_count || 1} independent source(s) with timeline verification on AI HOT.`;

  const heat = Math.round(event?.heat_score || 0);
  const srcCount = event?.source_count || 1;

  return new ImageResponse(
    (
      <div
        style={{
          width: "100%",
          height: "100%",
          display: "flex",
          flexDirection: "column",
          justifyContent: "space-between",
          padding: "52px 64px",
          background: "linear-gradient(135deg, #090e1c 0%, #101b36 55%, #1d1a46 100%)",
          color: "#f8fafc",
          fontFamily: "sans-serif",
        }}
      >
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center" }}>
          <div style={{ display: "flex", alignItems: "center", gap: "14px", fontSize: "21px", fontWeight: 700 }}>
            <span style={{ color: "#38bdf8" }}>AI HOT</span>
            <span style={{ color: "#475569" }}>|</span>
            <span
              style={{
                padding: "4px 12px",
                borderRadius: "8px",
                border: `1px solid ${cred.color}`,
                color: cred.color,
                fontSize: "17px",
              }}
            >
              {cred.label}
            </span>
            <span style={{ color: "#94a3b8", fontSize: "18px", fontWeight: 500 }}>{cat}</span>
          </div>

          <div style={{ display: "flex", alignItems: "center", gap: "16px", fontSize: "20px", fontWeight: 700 }}>
            <span style={{ color: "#fbbf24" }}>HEAT {heat}</span>
            <span style={{ color: "#64748b" }}>·</span>
            <span style={{ color: "#cbd5e1" }}>{srcCount} SOURCES</span>
          </div>
        </div>

        <div style={{ display: "flex", flexDirection: "column", gap: "20px" }}>
          <div style={{ fontSize: "48px", fontWeight: 700, lineHeight: 1.18, color: "#ffffff" }}>
            {headline}
          </div>
          <div style={{ fontSize: "24px", lineHeight: 1.45, color: "#cbd5e1" }}>
            {subline}
          </div>
          {entities.length > 0 && (
            <div style={{ display: "flex", flexWrap: "wrap", gap: "10px", marginTop: "6px" }}>
              {entities.map((ent) => (
                <span
                  key={ent}
                  style={{
                    padding: "6px 14px",
                    borderRadius: "8px",
                    background: "rgba(148, 163, 184, 0.16)",
                    color: "#e2e8f0",
                    fontSize: "19px",
                  }}
                >
                  #{ent}
                </span>
              ))}
            </div>
          )}
        </div>

        <div
          style={{
            display: "flex",
            justifyContent: "space-between",
            alignItems: "center",
            borderTop: "1px solid rgba(148, 163, 184, 0.25)",
            paddingTop: "22px",
            fontSize: "20px",
            color: "#94a3b8",
          }}
        >
          <span>{sources.length ? `Sources: ${sources.join(" / ")}` : "Verified Multi-Source AI Event Timeline"}</span>
          <span style={{ color: "#f8fafc", fontWeight: 600 }}>aihot.toolscc.xyz · @nowXono</span>
        </div>
      </div>
    ),
    { ...size }
  );
}
