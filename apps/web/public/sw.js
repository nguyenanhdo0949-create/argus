/*
 * Service worker của PWA giám thị (P3.9).
 * - Tài nguyên tĩnh có băm trong tên (/_next/static) lưu cache để mở lại nhanh và dùng được khi mạng chập chờn.
 * - Điều hướng trang khi mất mạng ⇒ trang ngoại tuyến tĩnh (/offline.html) thay cho trang lỗi của trình duyệt.
 * - KHÔNG lưu phản hồi /api (vụ việc, thí sinh là dữ liệu cá nhân) — luôn lấy từ mạng.
 */
const VERSION = "argus-pwa-v1"
const OFFLINE = "/offline.html"

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches
      .open(VERSION)
      .then((cache) => cache.addAll([OFFLINE, "/icon.svg"]))
      .then(() => self.skipWaiting())
  )
})

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== VERSION).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  )
})

self.addEventListener("fetch", (event) => {
  const req = event.request
  const url = new URL(req.url)
  if (req.method !== "GET" || url.origin !== self.location.origin) return
  if (url.pathname.startsWith("/api/")) return // dữ liệu cá nhân: không bao giờ vào cache
  if (url.pathname.startsWith("/_next/static/")) {
    event.respondWith(
      caches.open(VERSION).then(async (cache) => {
        const hit = await cache.match(req)
        if (hit) return hit
        const res = await fetch(req)
        if (res.ok) await cache.put(req, res.clone())
        return res
      })
    )
    return
  }
  if (req.mode === "navigate") {
    event.respondWith(fetch(req).catch(() => caches.match(OFFLINE)))
  }
})
