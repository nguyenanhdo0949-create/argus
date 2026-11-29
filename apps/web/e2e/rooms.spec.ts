import { expect, test, type APIRequestContext } from "@playwright/test"

import { expectAccessible, login, ORG, password, USERS } from "./fixtures"

/** Gọi Core qua Console (rewrite cùng nguồn gốc) bằng token của tài khoản trình diễn — ngữ cảnh yêu cầu RIÊNG,
 * không chung cookie với trình duyệt (cookie refresh sẽ khiến trang đăng nhập tự chuyển hướng). */
async function apiAs(request: APIRequestContext, username: string) {
  const r = await request.post("/api/v1/auth/login", {
    data: { org_code: ORG, username, password: password() },
  })
  expect(r.ok()).toBeTruthy()
  const { access_token } = (await r.json()) as { access_token: string }
  return { Authorization: `Bearer ${access_token}` }
}

test("Sơ đồ phòng: kéo-thả ghế, phím mũi tên, chặn ghế chồng nhau, lưu (P3.5)", async ({
  page,
  request,
}) => {
  // Phòng mới chưa có ca xếp chỗ (phòng trình diễn đã xếp chỗ ⇒ sơ đồ bị khóa đúng quy tắc)
  const headers = await apiAs(request, USERS.admin)
  const sites = (await (
    await request.get("/api/v1/sites", { headers })
  ).json()) as { id: string }[]
  const code = `E2E${Date.now() % 1_000_000}`
  const room = (await (
    await request.post("/api/v1/rooms", {
      headers,
      data: { site_id: sites[0].id, code, name: `Phòng ${code}` },
    })
  ).json()) as { id: string }
  const layout = await request.put(`/api/v1/rooms/${room.id}/layout`, {
    headers,
    data: { rows: 2, cols: 3 },
  })
  expect(layout.ok()).toBeTruthy()

  await login(page, USERS.admin, `/rooms/${room.id}`)
  await page.getByRole("tab", { name: "Chỉnh tay (kéo-thả)" }).click()
  const editor = page.getByRole("group", { name: /^Sơ đồ chỉnh tay phòng/ })
  await expect(editor).toBeVisible()
  const status = page.getByText(/ghế đã đổi vị trí|Chưa có thay đổi/)
  await expect(status).toHaveText("Chưa có thay đổi")
  await expectAccessible(page)

  // Kéo ghế A1 bằng chuột: lên phía bảng, sang trái (~0,5 m mỗi chiều)
  const a1 = editor.getByRole("button", { name: /^Ghế A1:/ })
  const box = await a1.boundingBox()
  if (!box) throw new Error("không thấy ghế A1")
  const cx = box.x + box.width / 2
  const cy = box.y + box.height / 2
  await page.mouse.move(cx, cy)
  await page.mouse.down()
  await page.mouse.move(cx - 30, cy - 40, { steps: 6 })
  await page.mouse.up()
  await expect(status).toHaveText("1 ghế đã đổi vị trí (chưa lưu)")
  await expect(a1).not.toHaveAttribute("aria-label", /ngang 1,00 m, dọc 1,50 m/)

  // Phím mũi tên: A2 sang phải 3 bước 0,1 m (2,20 → 2,50 m)
  const a2 = editor.getByRole("button", { name: /^Ghế A2:/ })
  await a2.focus()
  for (let i = 0; i < 3; i++) await page.keyboard.press("ArrowRight")
  await expect(a2).toHaveAttribute("aria-label", /ngang 2,50 m/)
  await expect(status).toHaveText("2 ghế đã đổi vị trí (chưa lưu)")

  // A3 dời sát A2 (Shift = 0,5 m) ⇒ cảnh báo, không cho lưu; dời lại ⇒ hết cảnh báo
  const a3 = editor.getByRole("button", { name: /^Ghế A3:/ })
  await a3.focus()
  await page.keyboard.press("Shift+ArrowLeft")
  await page.keyboard.press("Shift+ArrowLeft")
  const clash = page.getByRole("alert").filter({ hasText: "quá gần nhau" })
  await expect(clash).toContainText("A2–A3")
  const save = page.getByRole("button", { name: "Lưu vị trí" })
  await expect(save).toBeDisabled()
  await page.keyboard.press("Shift+ArrowRight")
  await page.keyboard.press("Shift+ArrowRight")
  await expect(clash).toBeHidden()
  await expect(status).toHaveText("2 ghế đã đổi vị trí (chưa lưu)")

  await save.click()
  await expect(page.getByText("Đã lưu vị trí 2 ghế.")).toBeVisible()
  await expect(status).toHaveText("Chưa có thay đổi")
  const seats = (await (
    await request.get(`/api/v1/rooms/${room.id}/seats`, { headers })
  ).json()) as { label: string; x_m: number; y_m: number }[]
  const by = Object.fromEntries(seats.map((s) => [s.label, s]))
  expect(by.A2.x_m).toBeCloseTo(2.5, 3)
  expect(by.A3.x_m).toBeCloseTo(3.4, 3)
  expect(by.A1.y_m).toBeLessThan(1.5)
})
