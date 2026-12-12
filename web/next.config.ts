import type { NextConfig } from "next";

const backendOrigin = (process.env.BACKEND_INTERNAL_URL || "http://127.0.0.1:8000").replace(/\/+$/, "");

const nextConfig: NextConfig = {
  output: "standalone",
  async rewrites() {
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
