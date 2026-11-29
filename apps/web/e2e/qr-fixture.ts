/**
 * Video giả cho camera của Chrome (--use-file-for-fake-video-capture): khung YUV4MPEG2 chứa mã QR theo định dạng
 * CCCD gắn chip với dữ liệu TỔNG HỢP (mã tỉnh 000 không tồn tại ⇒ không trùng số của người thật).
 */
import { existsSync, mkdirSync, writeFileSync } from "node:fs"
import path from "node:path"

import QRCode from "qrcode"

export const QR_NATIONAL_ID = "000203000001" // thí sinh TS0001 của dữ liệu trình diễn (seed.py)
const QR_TEXT = `${QR_NATIONAL_ID}||Thi Sinh Mo Phong|01012007|Nam|Du lieu mo phong|01012022`

export function ensureQrVideo(file: string): string {
  if (existsSync(file)) return file
  const W = 640
  const H = 480
  const qr = QRCode.create(QR_TEXT, { errorCorrectionLevel: "M" })
  const n = qr.modules.size
  const quiet = 4
  const px = Math.floor(400 / (n + 2 * quiet))
  const size = px * (n + 2 * quiet)
  const ox = Math.floor((W - size) / 2)
  const oy = Math.floor((H - size) / 2)
  const y = Buffer.alloc(W * H, 70) // nền xám tối (bàn kiosk)
  for (let r = 0; r < size; r++)
    for (let c = 0; c < size; c++) {
      const mr = Math.floor(r / px) - quiet
      const mc = Math.floor(c / px) - quiet
      const dark =
        mr >= 0 && mc >= 0 && mr < n && mc < n && qr.modules.get(mr, mc) === 1
      y[(oy + r) * W + ox + c] = dark ? 16 : 235
    }
  const chroma = Buffer.alloc((W / 2) * (H / 2), 128)
  const frame = Buffer.concat([Buffer.from("FRAME\n"), y, chroma, chroma])
  mkdirSync(path.dirname(file), { recursive: true })
  writeFileSync(
    file,
    Buffer.concat([
      Buffer.from(`YUV4MPEG2 W${W} H${H} F10:1 Ip A1:1 C420jpeg\n`),
      ...Array.from({ length: 10 }, () => frame),
    ])
  )
  return file
}
