/** Giờ nhập trên biểu mẫu luôn hiểu là giờ Việt Nam (UTC+7), bất kể múi giờ của máy trình duyệt. */
const VN_OFFSET_MIN = 7 * 60

export function vnLocalToIso(local: string): string {
  // "2026-11-22T08:00" → "2026-11-22T08:00:00+07:00"
  return local.length === 16 ? `${local}:00+07:00` : `${local}+07:00`
}

export function isoToVnLocal(iso: string | Date): string {
  const d = new Date(iso)
  const vn = new Date(d.getTime() + VN_OFFSET_MIN * 60_000)
  return vn.toISOString().slice(0, 16)
}

export function roundedVnLocal(minutesFromNow: number, step = 15): string {
  const ms = step * 60_000
  const t = Math.ceil((Date.now() + minutesFromNow * 60_000) / ms) * ms
  return isoToVnLocal(new Date(t))
}
