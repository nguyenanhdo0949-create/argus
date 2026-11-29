import { expect, test, type Locator } from "@playwright/test"

import { expectAccessible, login, USERS } from "./fixtures"

/** Vị trí phát hiện tại (giây) của các video. */
function positions(videos: Locator[]): Promise<number[]> {
  return Promise.all(
    videos.map((v) => v.evaluate((el: HTMLVideoElement) => el.currentTime))
  )
}

test("Bằng chứng: phát đồng bộ hai góc quay cùng khoảnh khắc (P3.4)", async ({
  page,
}) => {
  await login(page, USERS.chief)
  await page
    .getByRole("complementary", { name: "Vụ việc đang mở" })
    .getByRole("link", { name: /Sử dụng điện thoại/ })
    .click()
  await expect(page).toHaveURL(/\/incidents\/[0-9a-f-]{36}$/)

  // Hai clip (camera đầu phòng + cuối phòng) ⇒ mặc định xem đồng bộ
  await expect(
    page.getByRole("button", { name: "Đồng bộ 2 góc quay", pressed: true })
  ).toBeVisible()
  const player = page.getByRole("region", { name: "Phát đồng bộ 2 góc quay" })
  const videos = [
    player.getByLabel("Góc quay cam-front"),
    player.getByLabel("Góc quay cam-back"),
  ]
  for (const v of videos) {
    await expect(v).toBeVisible()
    await expect
      .poll(() => v.evaluate((el: HTMLVideoElement) => el.readyState))
      .toBeGreaterThanOrEqual(2)
  }
  await expect(player.getByText("Đầu phòng")).toBeVisible()
  await expect(player.getByText("Cuối phòng")).toBeVisible()
  const clock = player.getByTestId("sync-clock")
  await expect(clock).toContainText("0,0 / 10,0 s")
  await expectAccessible(page)

  // Phát: cả hai góc chạy theo cùng một đồng hồ
  await player.getByRole("button", { name: "Phát đồng bộ" }).click()
  await expect(player.getByRole("button", { name: "Tạm dừng" })).toBeVisible()
  await expect
    .poll(async () => Math.min(...(await positions(videos))), {
      timeout: 15_000,
    })
    .toBeGreaterThan(1.5)
  await player.getByRole("button", { name: "Tạm dừng" }).click()
  const [a, b] = await positions(videos)
  expect(Math.abs(a - b)).toBeLessThan(0.35)

  // Tua bằng bàn phím trên thanh thời gian, rồi từng bước ±1 s: mọi góc tới đúng mốc
  const slider = player.getByRole("slider", { name: "Mốc thời gian" })
  await slider.focus()
  await page.keyboard.press("End")
  await expect(clock).toContainText("10,0 / 10,0 s")
  await page.keyboard.press("Home")
  await expect(clock).toContainText("0,0 / 10,0 s")
  await player.getByRole("button", { name: "Tới 1 s" }).click()
  await player.getByRole("button", { name: "Tới 1 s" }).click()
  await player.getByRole("button", { name: "Lùi 1 s" }).click()
  await expect(clock).toContainText("1,0 / 10,0 s")
  await expect
    .poll(async () =>
      (await positions(videos)).every((t) => Math.abs(t - 1) < 0.1)
    )
    .toBe(true)

  // Tốc độ 2×: video phát với tốc độ đã chọn
  await player.getByRole("button", { name: "2×" }).click()
  await player.getByRole("button", { name: "Phát đồng bộ" }).click()
  await expect
    .poll(() =>
      Promise.all(
        videos.map((v) => v.evaluate((el: HTMLVideoElement) => el.playbackRate))
      )
    )
    .toEqual([2, 2])
  await player.getByRole("button", { name: "Tạm dừng" }).click()

  // Chuyển về xem từng bằng chứng
  await page.getByRole("button", { name: "Từng bằng chứng" }).click()
  await expect(player).toBeHidden()
  await expect(
    page.getByRole("list", { name: "Danh sách bằng chứng" })
  ).toBeVisible()
})
