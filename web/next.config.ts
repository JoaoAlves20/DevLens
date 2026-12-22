import type { NextConfig } from "next";

const config: NextConfig = {
  // Static files, served by devlens serve (ADR 0002).
  output: "export",
  trailingSlash: true,
  // The same source gives the same files, so CI can check that the committed build is current.
  generateBuildId: async () => "devlens",
  images: { unoptimized: true },
  poweredByHeader: false,
  productionBrowserSourceMaps: false,
};

export default config;
