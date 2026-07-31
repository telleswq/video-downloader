import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  images: {
    // Hosts conhecidos de thumbnails do YouTube retornados pelo backend.
    remotePatterns: [
      { protocol: "https", hostname: "i.ytimg.com" },
      { protocol: "https", hostname: "*.ytimg.com" },
      { protocol: "https", hostname: "img.youtube.com" },
      { protocol: "https", hostname: "yt3.ggpht.com" },
      { protocol: "https", hostname: "*.ggpht.com" },
    ],
  },
};

export default nextConfig;
