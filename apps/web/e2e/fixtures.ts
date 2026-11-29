/** Tiện ích dùng chung cho kiểm thử e2e: đăng nhập tài khoản trình diễn, kiểm trợ năng bằng axe. */
import AxeBuilder from "@axe-core/playwright"
import { expect, type APIRequestContext, type Page } from "@playwright/test"

export const ORG = "DEMO"

/** Tài khoản của dữ liệu trình diễn (apps/api/src/argus_api/seed.py, scripts/showcase.py). */
export const USERS = {
  admin: "admin",
  coordinator: "khaothi",
  chief: "truongdiem",
  proctor: "gt03",
} as const

export function password(): string {
  const pw = process.env.ARGUS_E2E_PASSWORD
  if (!pw)
    throw new Error(
      "Thiếu ARGUS_E2E_PASSWORD (playwright.config.ts đọc từ seed.py)"
    )
  return pw
}

export async function login(
  page: Page,
  username: string,
  next = "/"
): Promise<void> {
  await page.goto(`/login?next=${encodeURIComponent(next)}`)
  await page.getByLabel("Mã tổ chức").fill(ORG)
  await page.getByLabel("Tên đăng nhập").fill(username)
  await page.getByLabel("Mật khẩu").fill(password())
  await page.getByRole("button", { name: "Đăng nhập" }).click()
  await expect(page).not.toHaveURL(/\/login/)
}

/** Không có vi phạm WCAG 2.1 A/AA mức nghiêm trọng (serious/critical) trên trang hiện tại. */
export async function expectAccessible(
  page: Page,
  exclude: string[] = []
): Promise<void> {
  let builder = new AxeBuilder({ page }).withTags([
    "wcag2a",
    "wcag2aa",
    "wcag21a",
    "wcag21aa",
  ])
  for (const sel of exclude) builder = builder.exclude(sel)
  const { violations } = await builder.analyze()
  const blocking = violations
    .filter((v) => v.impact === "serious" || v.impact === "critical")
    .map(
      (v) =>
        `${v.id} (${v.impact}): ${v.help} — ${v.nodes
          .map((n) => n.target.join(" "))
          .slice(0, 3)
          .join(" | ")}`
    )
  expect(blocking, blocking.join("\n")).toEqual([])
}

/**
 * Tiêu đề xác thực để gọi Core qua Console (rewrite cùng nguồn gốc) bằng tài khoản trình diễn. Dùng ngữ cảnh yêu cầu
 * RIÊNG (fixture `request`), không chung cookie với trình duyệt — cookie refresh sẽ khiến trang đăng nhập tự chuyển.
 */
export async function apiHeaders(
  request: APIRequestContext,
  username: string
): Promise<Record<string, string>> {
  const r = await request.post("/api/v1/auth/login", {
    data: { org_code: ORG, username, password: password() },
  })
  expect(r.ok()).toBeTruthy()
  const { access_token } = (await r.json()) as { access_token: string }
  return { Authorization: `Bearer ${access_token}` }
}
