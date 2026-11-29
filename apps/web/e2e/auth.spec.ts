import { expect, test } from "@playwright/test"

import { expectAccessible, login, ORG, USERS } from "./fixtures"

test.describe("Đăng nhập", () => {
  test("trang đăng nhập đạt WCAG 2.1 AA", async ({ page }) => {
    await page.goto("/login")
    await expect(
      page.getByRole("heading", { name: "Đăng nhập", level: 1 })
    ).toBeVisible()
    await expectAccessible(page)
  })

  test("sai mật khẩu và tài khoản không tồn tại nhận cùng một thông báo", async ({
    page,
  }) => {
    const attempt = async (username: string) => {
      await page.goto("/login")
      await page.getByLabel("Mã tổ chức").fill(ORG)
      await page.getByLabel("Tên đăng nhập").fill(username)
      await page.getByLabel("Mật khẩu").fill("sai-mat-khau-kiem-thu")
      await page.getByRole("button", { name: "Đăng nhập" }).click()
      const alert = page.locator('[role="alert"]', { hasText: /\S/ })
      await expect(alert).toBeVisible()
      return (await alert.textContent())?.trim()
    }
    // gt01 không dùng ở test khác ⇒ một lần sai không ảnh hưởng khóa tạm của tài khoản khác
    const wrongPassword = await attempt("gt01")
    const unknownUser = await attempt("khong-ton-tai-e2e")
    expect(wrongPassword).toBeTruthy()
    expect(unknownUser).toBe(wrongPassword) // không cho dò tài khoản tồn tại
    await expect(page).toHaveURL(/\/login/)
  })

  test("đăng nhập, đăng xuất, trang cần quyền chuyển về đăng nhập", async ({
    page,
  }) => {
    await login(page, USERS.chief)
    await expect(
      page.getByRole("heading", { name: "Trung tâm chỉ huy", level: 1 })
    ).toBeVisible()
    await page.getByRole("button", { name: "Tài khoản" }).click()
    await page.getByRole("menuitem", { name: "Đăng xuất" }).click()
    await expect(page).toHaveURL(/\/login/)
    await page.goto("/triage")
    await expect(page).toHaveURL(/\/login/)
  })
})
