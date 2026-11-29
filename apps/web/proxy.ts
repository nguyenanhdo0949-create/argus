/**
 * Content-Security-Policy có nonce cho mọi trang (theo hướng dẫn CSP của Next.js 16 — proxy.ts).
 *
 * - Script chỉ chạy khi mang nonce của CHÍNH yêu cầu này ('strict-dynamic' cho bundle do Next nạp) ⇒
 *   một chuỗi bị chèn vào trang (XSS lưu trữ qua tên thí sinh, ghi chú…) không thể thực thi.
 * - style-src cho phép inline: thư viện giao diện (Base UI, Recharts) đặt thuộc tính style; rủi ro của
 *   CSS inline thấp hơn nhiều so với script và đổi lại không vỡ bố cục.
 * - Nguồn ngoài theo triển khai (WebSocket Core khi khác nguồn gốc, MediaMTX WHEP, kho S3 bằng chứng)
 *   đọc từ biến môi trường lúc chạy; mặc định dev trỏ tới các dịch vụ trong infra/compose/dev.yml.
 */
import { type NextRequest, NextResponse } from "next/server"

const isDev = process.env.NODE_ENV === "development"
const DEV_CONNECT =
  "ws://localhost:8000 ws://127.0.0.1:8000 http://localhost:8889 http://127.0.0.1:8889"
const DEV_MEDIA = "http://localhost:8333 http://127.0.0.1:8333"

function origins(name: string, devDefault: string): string {
  const v = process.env[name]?.trim()
  if (v)
    return v
      .split(/[\s,]+/)
      .filter((o) => /^(https?|wss?):\/\/[^\s'";]+$/.test(o))
      .join(" ")
  return isDev ? devDefault : ""
}

export function buildCsp(nonce: string): string {
  const connect = origins("ARGUS_CSP_CONNECT", DEV_CONNECT) // WS Core + MediaMTX (WHEP)
  const media = origins("ARGUS_CSP_MEDIA", DEV_MEDIA) // URL ký của kho S3 (ảnh/clip bằng chứng)
  return [
    "default-src 'self'",
    `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'${isDev ? " 'unsafe-eval'" : ""}`,
    "style-src 'self' 'unsafe-inline'",
    `img-src 'self' blob: data: ${media}`.trim(),
    `media-src 'self' blob: ${media}`.trim(),
    "font-src 'self'",
    `connect-src 'self' ${connect}`.trim(),
    "worker-src 'self' blob:",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
    ...(isDev ? [] : ["upgrade-insecure-requests"]),
  ].join("; ")
}

export function proxy(request: NextRequest) {
  const nonce = Buffer.from(crypto.randomUUID()).toString("base64")
  const csp = buildCsp(nonce)
  const requestHeaders = new Headers(request.headers)
  requestHeaders.set("x-nonce", nonce)
  requestHeaders.set("Content-Security-Policy", csp)
  const response = NextResponse.next({ request: { headers: requestHeaders } })
  response.headers.set("Content-Security-Policy", csp)
  if (request.nextUrl.protocol === "https:") {
    response.headers.set(
      "Strict-Transport-Security",
      "max-age=31536000; includeSubDomains"
    )
  }
  return response
}

export const config = {
  matcher: [
    {
      // Bỏ qua /api (Core), /_next/* (tệp tĩnh, ảnh, kênh HMR WebSocket của dev) và tệp tĩnh gốc
      source: "/((?!api|_next|favicon.ico|icon.svg|manifest.webmanifest).*)",
      missing: [
        { type: "header", key: "next-router-prefetch" },
        { type: "header", key: "purpose", value: "prefetch" },
      ],
    },
  ],
}
