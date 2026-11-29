/**
 * Mã QR trên CCCD gắn chip: các trường cách nhau bằng "|":
 *   số CCCD (12 số) | số CMND cũ (9 số, có thể trống) | họ tên | ngày sinh ddmmyyyy | giới tính | nơi thường trú | ngày cấp
 *
 * ARGUS chỉ cần số CCCD để tìm thí sinh — các trường còn lại (họ tên, ngày sinh, địa chỉ) bị bỏ NGAY tại đây và không
 * bao giờ rời thiết bị (tối thiểu hóa dữ liệu, Luật Bảo vệ dữ liệu cá nhân 2025).
 */
export type CccdScan = { nationalId: string }

const ID = /^\d{12}$/

export function parseCccdQr(text: string): CccdScan | null {
  const fields = text.trim().split("|")
  if (fields.length < 6 || fields.length > 8) return null
  const id = fields[0].trim()
  return ID.test(id) ? { nationalId: id } : null
}

/** Hiển thị che bớt: 079203****45 — đủ để thí sinh nhận ra số của mình. */
export function maskNationalId(id: string): string {
  return id.length === 12 ? `${id.slice(0, 6)}****${id.slice(10)}` : "••••"
}
