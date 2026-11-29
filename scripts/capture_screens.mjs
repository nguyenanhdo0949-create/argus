// Chụp ảnh giao diện Console thật (P7.2) cho README, landing page, tài liệu — Chrome không giao diện qua CDP.
//
//   1. py -3.12 -m uv run python scripts/showcase.py            (dữ liệu trình diễn: tên tổng hợp, không ảnh người thật)
//   2. Core: scripts/showcase.py --serve (cổng 8000) · Console: pnpm --dir apps/web dev (cổng 3000)
//   3. node scripts/capture_screens.mjs [--out docs/img/screens]
//
// Không cần cài gói nào (Node ≥ 22 có sẵn WebSocket + fetch). CHROME=<đường dẫn> nếu Chrome không ở chỗ mặc định.
// Mật khẩu tài khoản trình diễn đọc từ seed.py (chỉ dành cho máy phát triển).
import { spawn } from "node:child_process"
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from "node:fs"
import { tmpdir } from "node:os"
import { join } from "node:path"

const args = process.argv.slice(2)
const OUT = args.includes("--out") ? args[args.indexOf("--out") + 1] : "docs/img/screens"
const WEB = process.env.ARGUS_WEB ?? "http://localhost:3000"
const API = process.env.ARGUS_API ?? "http://127.0.0.1:8000"
const CHROME = process.env.CHROME ?? "C:/Program Files/Google/Chrome/Application/chrome.exe"
const PORT = 9333
const PASSWORD = /DEMO_PASSWORD = "([^"]+)"/.exec(readFileSync("apps/api/src/argus_api/seed.py", "utf8"))[1]
const sleep = (ms) => new Promise((r) => setTimeout(r, ms))

async function api(path, token) {
  const r = await fetch(`${API}${path}`, { headers: token ? { Authorization: `Bearer ${token}` } : {} })
  if (!r.ok) throw new Error(`${path} → ${r.status}`)
  return r.json()
}
async function token(user) {
  const r = await fetch(`${API}/api/v1/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ org_code: "DEMO", username: user, password: PASSWORD }),
  })
  return (await r.json()).access_token
}

// ── Mã định danh trong dữ liệu trình diễn ──
const chiefTok = await token("truongdiem")
const sessions = await api("/api/v1/sessions", chiefTok)
const sess = sessions.find((s) => s.status === "IN_PROGRESS") ?? sessions[0]
const incidents = await api(`/api/v1/incidents?session_id=${sess.id}`, chiefTok)
const phone = incidents.find((i) => i.behaviors.includes("V04_PHONE_USE"))
const notes = incidents.find((i) => i.behaviors.includes("V07_NOTES"))
const rooms = await api("/api/v1/rooms", await token("admin"))
const a101 = rooms.find((r) => r.code === "A101")
const proctors = await api(`/api/v1/sessions/${sess.id}/proctors`, chiefTok)
const proctorA101 = proctors.find((p) => p.room_id === a101.id)?.username ?? "gt01"

const SHOTS = [
  { file: "console-command-center.png", user: "truongdiem", path: "/" },
  { file: "console-triage.png", user: "truongdiem", path: "/triage" },
  { file: "console-incident.png", user: "truongdiem", path: `/incidents/${phone.id}` },
  { file: "console-incident-notes.png", user: "truongdiem", path: `/incidents/${notes.id}` },
  { file: "console-session.png", user: "truongdiem", path: `/sessions/${sess.id}` },
  { file: "console-seating.png", user: "khaothi", path: `/exams/${sess.exam_id}` },
  { file: "console-room.png", user: "admin", path: `/rooms/${a101.id}` },
  { file: "console-devices.png", user: "admin", path: "/devices" },
  { file: "console-reports.png", user: "khaothi", path: "/reports" },
  { file: "console-audit.png", user: "thanhtra", path: "/admin/audit" },
  { file: "proctor-mobile.png", user: proctorA101, path: "/proctor", width: 390, height: 844, scale: 3, mobile: true },
]

// ── Chrome + CDP ──
const profile = mkdtempSync(join(tmpdir(), "argus-shots-"))
const chrome = spawn(CHROME, [
  "--headless=new",
  `--remote-debugging-port=${PORT}`,
  `--user-data-dir=${profile}`,
  "--no-first-run",
  "--hide-scrollbars",
  "--force-color-profile=srgb",
  "--lang=vi-VN",
  "about:blank",
])
let targets
for (let i = 0; i < 50 && !targets; i++) {
  await sleep(200)
  targets = await fetch(`http://127.0.0.1:${PORT}/json/list`).then((r) => r.json()).catch(() => undefined)
}
const page = targets.find((t) => t.type === "page")
const ws = new WebSocket(page.webSocketDebuggerUrl)
await new Promise((r) => ws.addEventListener("open", r, { once: true }))
let nextId = 0
const pending = new Map()
ws.addEventListener("message", (m) => {
  const msg = JSON.parse(m.data)
  if (msg.id && pending.has(msg.id)) {
    const { resolve, reject } = pending.get(msg.id)
    pending.delete(msg.id)
    msg.error ? reject(new Error(msg.error.message)) : resolve(msg.result)
  }
})
const send = (method, params = {}) =>
  new Promise((resolve, reject) => {
    const id = ++nextId
    pending.set(id, { resolve, reject })
    ws.send(JSON.stringify({ id, method, params }))
  })
const evaluate = async (expression) =>
  (await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true })).result.value
async function waitFor(expression, timeout = 20000) {
  const end = Date.now() + timeout
  while (Date.now() < end) {
    if (await evaluate(expression).catch(() => false)) return true
    await sleep(150)
  }
  throw new Error(`Hết giờ chờ: ${expression}`)
}
async function go(url) {
  await send("Page.navigate", { url })
  await waitFor("document.readyState === 'complete'")
}

await send("Page.enable")
await send("Runtime.enable")
await send("Network.enable")
await send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: "dark" }, { name: "prefers-reduced-motion", value: "reduce" }] })
mkdirSync(OUT, { recursive: true })

let current = null
for (const s of SHOTS) {
  await send("Emulation.setDeviceMetricsOverride", {
    width: s.width ?? 1440,
    height: s.height ?? 900,
    deviceScaleFactor: s.scale ?? 2,
    mobile: !!s.mobile,
  })
  if (current !== s.user) {
    await send("Network.clearBrowserCookies")
    await go(`${WEB}/login`)
    await waitFor("!!document.querySelector('#username')")
    await evaluate(`(() => {
      document.querySelector('#org').value = 'DEMO'
      document.querySelector('#username').value = ${JSON.stringify(s.user)}
      document.querySelector('#password').value = ${JSON.stringify(PASSWORD)}
      document.querySelector('form').requestSubmit()
      return true
    })()`)
    await waitFor("location.pathname !== '/login'")
    current = s.user
  }
  await go(`${WEB}${s.path}`)
  await sleep(3500) // dữ liệu (TanStack Query) + kênh realtime
  // Nút công cụ của Next.js chỉ có ở chế độ dev — không thuộc giao diện sản phẩm
  await evaluate("document.querySelectorAll('nextjs-portal').forEach((e) => e.remove()), true")
  const shot = await send("Page.captureScreenshot", { format: "png" })
  writeFileSync(join(OUT, s.file), Buffer.from(shot.data, "base64"))
  console.log(`✓ ${s.file}  (${s.user} ${s.path})`)
}

ws.close()
chrome.kill()
await sleep(500)
try {
  rmSync(profile, { recursive: true, force: true })
} catch {
  /* Chrome có thể còn giữ khóa tệp hồ sơ tạm — hệ điều hành tự dọn */
}
