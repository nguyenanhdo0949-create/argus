/**
 * Ghi khung hình cho video demo 3 phút theo docs/product/demo-video.md.
 *
 * - Mỗi vai một ngữ cảnh trình duyệt riêng (Trưởng điểm, giám thị trên điện thoại, thanh tra, khảo thí).
 * - Khung hình lấy bằng CDP screencast (JPEG + mốc thời gian); cảnh tĩnh không sinh khung, bộ ghép giữ khung cuối.
 * - Con trỏ chuột được vẽ bằng một phần tử phủ (screencast không chụp con trỏ hệ điều hành).
 * - Ghi `timeline.json` (cảnh, nguồn, mốc đầu/cuối, phụ đề) cho scripts/make_demo_video.py.
 */
import { mkdirSync, readFileSync, rmSync, writeFileSync } from "node:fs"
import { createServer, type Server } from "node:http"
import type { AddressInfo } from "node:net"
import path from "node:path"

import {
  type Browser,
  type BrowserContext,
  type CDPSession,
  devices,
  expect,
  type Locator,
  type Page,
  test,
} from "@playwright/test"

import { login, USERS } from "../fixtures"

const ROOT = path.resolve(import.meta.dirname, "../../../..")
const OUT = path.join(ROOT, "dist", "demo")
const FRAMES = path.join(OUT, "frames")

type Frame = { t: number; file: string; source: string }
type Segment = {
  scene: string
  source: string
  start: number
  end: number
  caption: string
  label: string
}

const frames: Frame[] = []
const segments: Segment[] = []
const now = () => Date.now() / 1000
const pause = (s: number) => new Promise((r) => setTimeout(r, s * 1000))

/** Con trỏ giả: vòng tròn theo mousemove (chỉ trong trình duyệt ghi demo). */
const CURSOR = `(() => {
  const ready = () => {
    if (document.getElementById("demo-cursor")) return
    const c = document.createElement("div")
    c.id = "demo-cursor"
    c.style.cssText = "position:fixed;left:-40px;top:-40px;width:22px;height:22px;border-radius:50%;" +
      "background:rgba(255,255,255,.25);border:2px solid #fff;box-shadow:0 0 0 2px rgba(0,0,0,.45);" +
      "pointer-events:none;z-index:2147483647;transform:translate(-50%,-50%);transition:transform .08s"
    document.documentElement.appendChild(c)
    document.addEventListener("mousemove", (e) => { c.style.left = e.clientX + "px"; c.style.top = e.clientY + "px" }, true)
    document.addEventListener("mousedown", () => { c.style.transform = "translate(-50%,-50%) scale(.7)" }, true)
    document.addEventListener("mouseup", () => { c.style.transform = "translate(-50%,-50%)" }, true)
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", ready); else ready()
})()`

class Screencast {
  private cdp: CDPSession | null = null
  private n = 0
  constructor(
    private readonly source: string,
    private readonly size: { width: number; height: number }
  ) {}

  async start(page: Page): Promise<void> {
    this.cdp = await page.context().newCDPSession(page)
    this.cdp.on(
      "Page.screencastFrame",
      async ({ data, metadata, sessionId }) => {
        const file = `${this.source}-${String(this.n++).padStart(5, "0")}.jpg`
        writeFileSync(path.join(FRAMES, file), Buffer.from(data, "base64"))
        frames.push({
          t: metadata.timestamp ?? now(),
          file,
          source: this.source,
        })
        await this.cdp
          ?.send("Page.screencastFrameAck", { sessionId })
          .catch(() => {})
      }
    )
    await this.cdp.send("Page.startScreencast", {
      format: "jpeg",
      quality: 90,
      maxWidth: this.size.width,
      maxHeight: this.size.height,
      everyNthFrame: 1,
    })
  }

  async stop(): Promise<void> {
    await this.cdp?.send("Page.stopScreencast").catch(() => {})
    await this.cdp?.detach().catch(() => {})
    this.cdp = null
  }
}

async function scene(
  name: string,
  source: string,
  label: string,
  caption: string,
  body: () => Promise<void>
): Promise<void> {
  const start = now()
  await body()
  segments.push({ scene: name, source, start, end: now(), caption, label })
}

async function glide(page: Page, target: Locator, click = true): Promise<void> {
  await target.scrollIntoViewIfNeeded()
  const box = await target.boundingBox()
  if (!box) throw new Error("Không thấy phần tử để di chuột tới")
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2, {
    steps: 25,
  })
  await pause(0.4)
  if (click)
    await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2)
}

async function typeSlowly(page: Page, text: string): Promise<void> {
  await page.keyboard.type(text, { delay: 55 })
}

async function newRole(
  browser: Browser,
  username: string,
  next: string,
  mobile = false
): Promise<{ ctx: BrowserContext; page: Page }> {
  const ctx = mobile
    ? await browser.newContext({
        ...devices["Pixel 7"],
        locale: "vi-VN",
        timezoneId: "Asia/Ho_Chi_Minh",
        colorScheme: "dark",
      })
    : await browser.newContext({
        viewport: { width: 1920, height: 1080 },
        locale: "vi-VN",
        timezoneId: "Asia/Ho_Chi_Minh",
        colorScheme: "dark",
      })
  await ctx.addInitScript(CURSOR)
  const page = await ctx.newPage()
  if (username) await login(page, username, next)
  return { ctx, page }
}

/** Máy chủ tĩnh cho trang giới thiệu (apps/landing) — cảnh niêm phong. */
function serveLanding(): Promise<Server> {
  const dir = path.join(ROOT, "apps", "landing")
  const types: Record<string, string> = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css",
    ".js": "text/javascript",
    ".webp": "image/webp",
    ".ttf": "font/ttf",
    ".svg": "image/svg+xml",
  }
  const server = createServer((req, res) => {
    const rel =
      decodeURIComponent((req.url ?? "/").split("?")[0]).replace(/^\/+/, "") ||
      "index.html"
    const file = path.normalize(path.join(dir, rel))
    if (!file.startsWith(dir)) return res.writeHead(403).end()
    try {
      const body = readFileSync(file)
      res.writeHead(200, {
        "Content-Type": types[path.extname(file)] ?? "application/octet-stream",
      })
      res.end(body)
    } catch {
      res.writeHead(404).end()
    }
  })
  return new Promise((resolve) =>
    server.listen(0, "127.0.0.1", () => resolve(server))
  )
}

test("ghi khung hình video demo", async ({ browser }) => {
  rmSync(OUT, { recursive: true, force: true })
  mkdirSync(FRAMES, { recursive: true })
  const desktop = new Screencast("desktop", { width: 1920, height: 1080 })
  const phone = new Screencast("phone", { width: 824, height: 1830 })

  // Đăng nhập trước (ngoài khung hình) cho từng vai
  const chief = await newRole(browser, USERS.chief, "/")
  const proctor = await newRole(browser, "gt05", "/proctor", true)
  const auditor = await newRole(browser, "thanhtra", "/admin/audit")
  const coord = await newRole(browser, USERS.coordinator, "/")
  const visitor = await newRole(browser, "", "/")
  const landing = await serveLanding()
  const landingUrl = `http://127.0.0.1:${(landing.address() as AddressInfo).port}`

  // S1 — Trung tâm chỉ huy
  const cc = chief.page
  await expect(
    cc.getByRole("heading", { name: "Trung tâm chỉ huy", level: 1 })
  ).toBeVisible()
  await cc.mouse.move(960, 540)
  await desktop.start(cc)
  await scene(
    "command-center",
    "desktop",
    "Trung tâm chỉ huy",
    "Máy Edge đặt cạnh camera xử lý hình ảnh ngay trong phòng. Về máy chủ của trường chỉ có sự kiện và clip đã băm — video không rời khỏi trường.",
    async () => {
      await pause(3)
      await glide(
        cc,
        cc.getByRole("button", { name: /^Ghế C4, .*Sử dụng điện thoại/ }),
        false
      )
      await pause(4)
      await glide(
        cc,
        cc
          .getByRole("complementary", { name: "Vụ việc đang mở" })
          .getByRole("listitem")
          .first(),
        false
      )
      await pause(5)
    }
  )
  await desktop.stop()

  // S2 — Điện thoại giám thị phòng A101
  const pp = proctor.page
  await expect(
    pp.getByRole("button", { name: /^C4 A101 Sử dụng điện thoại/ })
  ).toBeVisible()
  await phone.start(pp)
  await scene(
    "proctor-phone",
    "phone",
    "Điện thoại giám thị — phòng A101",
    "Cảnh báo đến đúng giám thị phòng A101, trong giờ trực. Giám thị tới tận ghế để xem.",
    async () => {
      await pause(3)
      await pp
        .getByRole("button", { name: /^C4 A101 Sử dụng điện thoại/ })
        .tap()
      await pause(3)
      await pp.getByRole("button", { name: "Tôi đang đến kiểm tra" }).tap()
      await expect(pp.getByText("Đã nhận — đến kiểm tra ghế.")).toBeVisible()
      await pause(4)
    }
  )
  await phone.stop()

  // S3 — Hàng đợi xử lý: vì sao cảnh báo, xác nhận cần người thứ hai
  await cc.goto("/triage")
  const viewer = cc.getByRole("region", { name: "Vụ việc đang xem" })
  await expect(viewer.getByRole("heading", { level: 2 })).toHaveText(
    "Sử dụng điện thoại"
  )
  await desktop.start(cc)
  await scene(
    "triage",
    "desktop",
    "Hàng đợi xử lý",
    "Mỗi cảnh báo nói rõ vì sao: vật thể, tư thế, thời gian, xác suất. Xác nhận phải mô tả điều đã thấy; vụ nghiêm trọng cần người thứ hai đồng ký.",
    async () => {
      await pause(2)
      await glide(
        cc,
        viewer.getByRole("heading", { name: "Vì sao hệ thống cảnh báo" }),
        false
      )
      await pause(4)
      await glide(cc, viewer.getByRole("button", { name: /Xác nhận vi phạm/ }))
      const dialog = cc.getByRole("dialog")
      await expect(dialog).toBeVisible()
      await pause(1)
      await dialog.getByLabel("Ghi chú").click()
      await typeSlowly(
        cc,
        "Thấy điện thoại trên đùi thí sinh, đã thu giữ và lập biên bản."
      )
      await glide(
        cc,
        dialog.getByRole("checkbox", {
          name: "Tôi đã trực tiếp chứng kiến tại phòng thi",
        })
      )
      await pause(0.8)
      await glide(cc, dialog.getByRole("button", { name: "Xác nhận vi phạm" }))
      await expect(
        cc.getByText(/cần người thứ hai có quyền đồng ký/)
      ).toBeVisible()
      await pause(4)
    }
  )
  await desktop.stop()

  // S4 — Vụ báo nhầm đã bỏ qua kèm lý do
  await cc.goto("/incidents")
  await cc.getByRole("button", { name: "Tất cả" }).click()
  await desktop.start(cc)
  await scene(
    "dismissed",
    "desktop",
    "Vụ việc đã bỏ qua",
    "Báo nhầm thì bỏ qua kèm lý do — dữ liệu đó giúp hiệu chỉnh hệ thống về sau.",
    async () => {
      await pause(1.5)
      await glide(cc, cc.getByRole("row", { name: /Phá hoại camera/ }))
      await expect(
        cc.getByText(/Giám thị đi ngang che camera/).first()
      ).toBeVisible()
      await glide(
        cc,
        cc.getByText(/Giám thị đi ngang che camera/).first(),
        false
      )
      await pause(5)
    }
  )
  await desktop.stop()

  // S5 — Trang giới thiệu: sửa một chữ, niêm phong vỡ
  const lp = visitor.page
  await lp.goto(`${landingUrl}/#niem-phong`)
  await lp.locator("#seal-demo").scrollIntoViewIfNeeded()
  await expect(lp.locator("#root-sealed")).not.toHaveText(
    "bật JavaScript để tính"
  )
  await desktop.start(lp)
  await scene(
    "seal",
    "desktop",
    "Niêm phong bằng chứng",
    "Hết ca, ARGUS niêm phong bằng chứng bằng gốc Merkle và chữ ký số. Sửa một chữ thôi — niêm phong vỡ, ai cũng kiểm chứng được.",
    async () => {
      await pause(3)
      await glide(lp, lp.locator("#minutes"))
      await lp.keyboard.press("End")
      await typeSlowly(lp, " (đã sửa)")
      await expect(lp.locator("#restore")).toBeVisible()
      await pause(5)
      await glide(lp, lp.locator("#restore"))
      await pause(4)
    }
  )
  await desktop.stop()

  // S6 — Thanh tra xác minh chuỗi kiểm toán
  const ap = auditor.page
  await expect(
    ap.getByRole("heading", { name: "Nhật ký kiểm toán", level: 1 })
  ).toBeVisible()
  await desktop.start(ap)
  await scene(
    "audit",
    "desktop",
    "Nhật ký kiểm toán",
    "Mọi thao tác nhạy cảm nối thành chuỗi băm; cơ sở dữ liệu chặn sửa và xóa.",
    async () => {
      await pause(2.5)
      await glide(
        ap,
        ap.getByRole("button", { name: "Xác minh toàn bộ chuỗi" })
      )
      await expect(ap.locator("p.text-ok")).toBeVisible({ timeout: 30_000 })
      await pause(5)
    }
  )
  await desktop.stop()

  // S7 — Lập kế hoạch: sơ đồ chỗ ngồi, phân công giám thị
  const kp = coord.page
  await kp.locator('a[href^="/sessions/"]').first().click()
  await expect(
    kp.getByRole("group", { name: "Sơ đồ chỗ ngồi phòng A101" })
  ).toBeVisible()
  await desktop.start(kp)
  await scene(
    "planning",
    "desktop",
    "Lập kế hoạch thi",
    "Trước giờ thi: xếp chỗ 1.000 thí sinh trong 1,8 giây; phân công giám thị cho 3.000 thí sinh trong 0,3 giây (số đo thật).",
    async () => {
      await pause(3)
      await glide(kp, kp.getByRole("tab", { name: "Giám thị" }))
      await pause(1.5)
      await glide(kp, kp.getByRole("button", { name: "Thử phương án" }))
      await expect(kp.getByText(/Kết quả: (OPTIMAL|FEASIBLE)/)).toBeVisible({
        timeout: 45_000,
      })
      await pause(5)
    }
  )
  await desktop.stop()

  writeFileSync(
    path.join(OUT, "timeline.json"),
    JSON.stringify({ frames, segments }, null, 1),
    "utf8"
  )
  landing.close()
  for (const r of [chief, proctor, auditor, coord, visitor]) await r.ctx.close()
  expect(segments).toHaveLength(7)
})
