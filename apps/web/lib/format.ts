/** Định dạng theo chuẩn Việt Nam, múi giờ Asia/Ho_Chi_Minh. */

const TZ = "Asia/Ho_Chi_Minh"

const dtFmt = new Intl.DateTimeFormat("vi-VN", {
  timeZone: TZ,
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
})
const tFmt = new Intl.DateTimeFormat("vi-VN", {
  timeZone: TZ,
  hour: "2-digit",
  minute: "2-digit",
  second: "2-digit",
  hour12: false,
})
const dFmt = new Intl.DateTimeFormat("vi-VN", {
  timeZone: TZ,
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
})
const rel = new Intl.RelativeTimeFormat("vi", { numeric: "auto" })
const num = new Intl.NumberFormat("vi-VN")

export function fmtDateTime(iso: string | null | undefined) {
  return iso ? dtFmt.format(new Date(iso)) : "—"
}

export function fmtTime(iso: string | number | Date | null | undefined) {
  return iso ? tFmt.format(new Date(iso)) : "—"
}

export function fmtDate(iso: string | null | undefined) {
  return iso ? dFmt.format(new Date(iso)) : "—"
}

export function fmtRelative(iso: string | null | undefined, now = Date.now()) {
  if (!iso) return "—"
  const s = Math.round((new Date(iso).getTime() - now) / 1000)
  const a = Math.abs(s)
  if (a < 45) return rel.format(s, "second")
  if (a < 2700) return rel.format(Math.round(s / 60), "minute")
  if (a < 86_400) return rel.format(Math.round(s / 3600), "hour")
  return rel.format(Math.round(s / 86_400), "day")
}

/** Đồng hồ ca thi: hh:mm:ss (dùng chữ số dạng bảng) */
export function fmtClock(totalSeconds: number) {
  const s = Math.max(0, Math.floor(totalSeconds))
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  const sec = s % 60
  return [h, m, sec].map((x) => String(x).padStart(2, "0")).join(":")
}

export function fmtPct(p: number | null | undefined, digits = 0) {
  return p == null ? "—" : `${(p * 100).toFixed(digits)}%`
}

export function fmtNum(n: number | null | undefined) {
  return n == null ? "—" : num.format(n)
}

export function fmtBytes(n: number | null | undefined) {
  if (n == null) return "—"
  if (n < 1024) return `${n} B`
  if (n < 1024 ** 2) return `${(n / 1024).toFixed(1)} KB`
  return `${(n / 1024 ** 2).toFixed(1)} MB`
}

export function shortHash(h: string | null | undefined, n = 10) {
  return h ? `${h.slice(0, n)}…` : "—"
}
