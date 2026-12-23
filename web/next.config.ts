import type { NextConfig } from "next";

// The static demo (D-137): DEVLENS_DEMO=1 reads files instead of the API, and DEVLENS_BASE_PATH is
// the folder where GitHub Pages publishes it ("/DevLens"). npm run build makes devlens serve's.
const demo = process.env.DEVLENS_DEMO === "1";
const basePath = demo ? (process.env.DEVLENS_BASE_PATH ?? "") : "";

const config: NextConfig = {
  // Static files, served by devlens serve (ADR 0002) or by GitHub Pages (the demo).
  output: "export",
  basePath,
  env: {
    NEXT_PUBLIC_DEVLENS_DEMO: demo ? "1" : "",
    NEXT_PUBLIC_DEVLENS_BASE_PATH: basePath,
  },
  trailingSlash: true,
  // The same source gives the same files, so CI can check that the committed build is current.
  generateBuildId: async () => "devlens",
  images: { unoptimized: true },
  poweredByHeader: false,
  productionBrowserSourceMaps: false,
};

export default config;
