import type { NextConfig } from "next";

const backendOrigin = (process.env.BACKEND_INTERNAL_URL || "http://127.0.0.1:8000").replace(/\/+$/, "");
const adminMode = process.env.NEXT_PUBLIC_ADMIN_MODE === "true";

const nextConfig: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  compress: true,
  basePath: adminMode ? "/admin" : "",
  experimental: {
    optimizePackageImports: ["lucide-react"],
  },
  async rewrites() {
    // The authenticated reverse proxy owns /admin/api and /admin/auth.
    if (adminMode) return [];
    if (process.env.NEXT_PUBLIC_READ_ONLY === "true") {
      return [{ source: "/api/:path*", destination: "/read/:path*" }];
    }
    return [
      {
        source: "/api/:path*",
        destination: `${backendOrigin}/api/:path*`,
      },
      {
        source: "/mcp",
        destination: `${backendOrigin}/mcp`,
      },
    ];
  },
};

export default nextConfig;
