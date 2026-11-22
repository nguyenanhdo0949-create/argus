import type { NextConfig } from "next"

/** Core API (FastAPI). Console gọi qua cùng nguồn gốc (rewrite) để cookie refresh SameSite=Strict hoạt động. */
const CORE_URL = process.env.ARGUS_CORE_URL ?? "http://127.0.0.1:8000"

const securityHeaders = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "same-origin" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Permissions-Policy", value: "camera=(self), microphone=(), geolocation=()" },
]

const nextConfig: NextConfig = {
  poweredByHeader: false,
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${CORE_URL}/api/:path*` }]
  },
  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }]
  },
}

export default nextConfig
