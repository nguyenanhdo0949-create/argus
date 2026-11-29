import { statSync } from "node:fs"

import { expect, test } from "@playwright/test"

import { expectAccessible, login, USERS } from "./fixtures"

test("Hàng đợi xử lý: ưu tiên, phím J/K, tiếp nhận bằng phím A, tải biên bản PDF", async ({
  page,
}) => {
  await login(page, USERS.chief, "/triage")
  await expect(
    page.getByRole("heading", { name: "Hàng đợi xử lý", level: 1 })
  ).toBeVisible()
  const queue = page.getByRole("complementary", { name: "Hàng đợi vụ việc" })
  const viewer = page.getByRole("region", { name: "Vụ việc đang xem" })
  const title = viewer.getByRole("heading", { level: 2 })

  await expect(queue.getByRole("listitem")).toHaveCount(3)
  await expect(title).toHaveText("Sử dụng điện thoại") // mức Nghiêm trọng, P cao nhất ⇒ đầu hàng
  await expectAccessible(page)

  await page.keyboard.press("j")
  await expect(title).not.toHaveText("Sử dụng điện thoại")
  await page.keyboard.press("k")
  await expect(title).toHaveText("Sử dụng điện thoại")

  // Tiếp nhận vụ "Nhìn bài người khác" bằng phím A (vụ điện thoại để dành cho kịch bản giám thị trên điện thoại)
  await queue.getByRole("button", { name: /Nhìn bài người khác/ }).click()
  await expect(title).toHaveText("Nhìn bài người khác")
  await page.keyboard.press("a")
  await expect(
    queue.getByRole("button", { name: /Nhìn bài người khác.*Đã tiếp nhận/ })
  ).toBeVisible()

  // Biên bản PDF của vụ đang xem
  await queue.getByRole("button", { name: /Tài liệu, phao/ }).click()
  await expect(title).toHaveText("Tài liệu, phao")
  const [download] = await Promise.all([
    page.waitForEvent("download"),
    viewer.getByRole("button", { name: "Tải biên bản" }).click(),
  ])
  expect(download.suggestedFilename()).toMatch(/^bien-ban-.*\.pdf$/)
  expect(statSync(await download.path()).size).toBeGreaterThan(2000)
})
