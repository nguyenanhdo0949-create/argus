import type { NextConfig } from "next"

/** Core API (FastAPI). Console gọi qua cùng nguồn gốc (rewrite) để cookie refresh SameSite=Strict hoạt động. */
const CORE_URL = process.env.ARGUS_CORE_URL ?? "http://127.0.0.1:8000"

const securityHeaders = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "same-origin" },
  { key: "X-Frame-Options", value: "DENY" },
  {
    key: "Permissions-Policy",
    value: "camera=(self), microphone=(), geolocation=()",
  },
  // Cô lập nguồn gốc (chống rò rỉ kiểu Spectre); CSP có nonce đặt trong proxy.ts
  { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
  { key: "Cross-Origin-Resource-Policy", value: "same-origin" },
]

/** Kiểm thử e2e (playwright.config.ts): bản build riêng `.next-e2e` chạy bằng `next start`, không đụng bản dev. */
const E2E = process.env.ARGUS_E2E === "1"

const nextConfig: NextConfig = {
  poweredByHeader: false,
  // Image Docker gọn: .next/standalone/server.js + chỉ các tệp node_modules thực sự dùng (apps/web/Dockerfile)
  output: E2E ? undefined : "standalone",
  distDir: E2E ? ".next-e2e" : ".next",
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${CORE_URL}/api/:path*` }]
  },
  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }]
  },
}

export default nextConfig
