import type { NextConfig } from "next";

const config: NextConfig = {
  // the tests run their own dev server next to yours, so they need their own build folder
  distDir: process.env.ERP_DIST_DIR || ".next",
  devIndicators: false, // no Next.js badge on screen during the demo
  async rewrites() {
    return [
      { source: "/__reset", destination: "/api/reset" },
      { source: "/healthz", destination: "/api/healthz" },
    ];
  },
};

export default config;
