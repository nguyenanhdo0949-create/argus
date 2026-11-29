import { expect, test } from "@playwright/test"

import { expectAccessible, login, USERS } from "./fixtures"

test("Đăng ký khuôn mặt qua webcam: ba khung theo hiệu lệnh để kiểm liveness (P3.5)", async ({
  page,
}) => {
  // Ghi lại tên các trường FormData mà Console gửi (chỉ trong trang kiểm thử)
  await page.addInitScript(() => {
    const w = window as unknown as { __formParts: string[][] }
    w.__formParts = []
    const original = window.fetch.bind(window)
    window.fetch = (input, init) => {
      if (init?.body instanceof FormData)
        w.__formParts.push([...init.body.keys()])
      return original(input, init)
    }
  })
  await login(page, USERS.coordinator, "/candidates")
  await page.getByLabel("Tìm thí sinh").fill("TS0060")
  const row = page.getByRole("row", { name: /TS0060/ })
  await row.click()
  const sheet = page.getByRole("dialog")
  // Ghi nhận đồng ý sinh trắc trước (dữ liệu tổng hợp) — không có đồng ý thì không có nút chụp
  await sheet.getByRole("button", { name: "Ghi nhận đồng ý" }).first().click()
  await expect(page.getByText("Đã ghi nhận đồng ý")).toBeVisible()
  await row.click()
  await page.getByRole("button", { name: "Chụp từ camera" }).click()

  // Camera giả của Chrome (--use-fake-device-for-media-stream) — không bật camera thật
  const dlg = page.getByRole("dialog", { name: "Chụp ảnh đăng ký" })
  await expect(dlg.getByText("Bước 1/3: Nhìn thẳng vào camera")).toBeVisible()
  await expect
    .poll(() =>
      dlg.locator("video").evaluate((v: HTMLVideoElement) => v.videoWidth)
    )
    .toBeGreaterThan(0)
  await dlg.getByRole("button", { name: "Chụp khung 1/3" }).click()
  await expect(dlg.getByText(/^Bước 2\/3: Quay mặt sang TRÁI/)).toBeVisible()
  await expectAccessible(page)
  await dlg.getByRole("button", { name: "Chụp lại từ đầu" }).click()
  await expect(dlg.getByText(/^Bước 1\/3/)).toBeVisible()
  await dlg.getByRole("button", { name: "Chụp khung 1/3" }).click()
  await dlg.getByRole("button", { name: "Chụp khung 2/3" }).click()
  await expect(dlg.getByText(/^Bước 3\/3: Quay mặt sang PHẢI/)).toBeVisible()

  // Gửi đủ ba khung; hình mẫu thử của thiết bị giả không có khuôn mặt ⇒ Core từ chối, không lưu mẫu
  const [resp] = await Promise.all([
    page.waitForResponse(
      (r) => r.url().includes("/enrollment") && r.request().method() === "POST"
    ),
    dlg.getByRole("button", { name: "Chụp và đăng ký" }).click(),
  ])
  // Chrome không lộ thân multipart chứa Blob cho công cụ kiểm thử ⇒ đọc tên trường FormData đã ghi lại trong trang
  expect(
    await page.evaluate(
      () => (window as unknown as { __formParts: string[][] }).__formParts
    )
  ).toContainEqual(["image", "frame_left", "frame_right"])
  expect(resp.status()).toBe(422)
  await expect(dlg).toBeHidden()
  // Hồ sơ thí sinh vẫn mở: chưa có mẫu khuôn mặt nào được lưu
  await expect(
    page.getByRole("dialog").getByText("Chưa đăng ký.")
  ).toBeVisible()
})
