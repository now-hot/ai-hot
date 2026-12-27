import type { MetadataRoute } from "next";
import { SITE_ORIGIN } from "@/lib/seo";

export default function robots(): MetadataRoute.Robots {
  return {
    rules: [
      {
        userAgent: "*",
        allow: ["/", "/events/", "/express", "/digest", "/topics/", "/entities/", "/insights/", "/rankings", "/muse", "/agent"],
        disallow: ["/admin", "/admin/", "/login", "/settings", "/api/"],
      },
    ],
    sitemap: `${SITE_ORIGIN}/sitemap.xml`,
  };
}
