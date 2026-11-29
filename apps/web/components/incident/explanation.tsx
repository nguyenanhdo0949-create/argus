"use client"

/**
 * "Vì sao hệ thống cảnh báo" — trình bày đóng góp của từng sự kiện bằng ngôn ngữ nghiệp vụ.
 * Mục tiêu: người duyệt hiểu được căn cứ mà không cần biết mô hình (giải thích được, Phần VI.9).
 */
import { BEHAVIOR, behaviorCode } from "@/lib/domain"
import { fmtTime } from "@/lib/format"

type Contribution = {
  event_id: string
  behavior: string
  state: string
  at: string
  confidence: number
  log_lr: number
  features: Record<string, string | number | boolean>
}

const TAMPER_KIND: Record<string, string> = {
  occluded: "che ống kính",
  displaced: "camera bị xoay/dịch",
  defocus: "mất nét",
  dark: "tắt sáng",
  frozen: "hình bị đóng băng",
  none: "không rõ",
}

const LABEL: Record<string, (v: string | number | boolean) => string | null> = {
  toward: (v) => `quay về phía ghế ${v}`,
  yaw_dev_deg: (v) =>
    `lệch hướng đầu ${Math.abs(Number(v)).toFixed(0)}° so với tư thế thường`,
  pitch_dev_deg: (v) =>
    Number(v) < -10 ? `cúi ${Math.abs(Number(v)).toFixed(0)}°` : null,
  object: (v) =>
    `phát hiện vật thể: ${v === "phone" ? "điện thoại" : v === "book" ? "sách/tài liệu" : v}`,
  det_score: (v) => `độ tin cậy nhận dạng ${(Number(v) * 100).toFixed(0)}%`,
  in_hand: (v) => (v ? "vật nằm trong tay" : "vật trên bàn"),
  held_up: (v) => (v ? "giơ lên trên mặt bàn" : null),
  hands_hidden: (v) => (v ? "hai tay khuất dưới bàn" : null),
  head_down_deg: (v) => `cúi đầu ${Math.abs(Number(v)).toFixed(0)}°`,
  hand_to_ear: (v) => `tay áp sát tai (${v} × bề rộng vai)`,
  with: (v) => `với ghế ${v}`,
  mutual_facing: (v) => (v ? "hai người quay mặt vào nhau" : null),
  mouth: (v) =>
    Number(v) > 0 ? `cử động miệng ${(Number(v) * 100).toFixed(0)}%` : null,
  hand_gap: (v) => `hai bàn tay cách nhau ${v} × bề rộng vai`,
  extra_persons: (v) => `${v} người thừa trong vùng ghế`,
  seated: (v) =>
    Number(v) > 0 ? `${v} người đang ngồi` : "người thừa đang đứng",
  reason: (v) =>
    v === "seat_empty"
      ? "ghế trống khi thí sinh đã vào chỗ trước đó"
      : String(v),
  kind: (v) => `kiểu: ${TAMPER_KIND[String(v)] ?? v}`,
  camera_id: (v) => `camera ${String(v).slice(0, 8)}`,
  score: (v) =>
    Number(v) >= 0 ? `điểm so khớp khuôn mặt ${Number(v).toFixed(3)}` : null,
  threshold: (v) => `ngưỡng ${v}`,
  streak: (v) => `${v} lần không khớp liên tiếp`,
  duration_s: (v) => `kéo dài ${Number(v).toFixed(1)} giây`,
  peak: (v) => `cường độ đỉnh ${(Number(v) * 100).toFixed(0)}%`,
  experimental: (v) => (v ? "tín hiệu thử nghiệm" : null),
}

const STATE: Record<string, string> = {
  ACTIVE: "Bắt đầu",
  UPDATED: "Cập nhật",
  ENDED: "Kết thúc",
}

export function Explanation({
  contributions,
}: {
  contributions: Contribution[]
}) {
  if (!contributions.length)
    return (
      <p className="text-sm text-muted-foreground">
        Chưa có dữ liệu giải thích cho vụ việc này.
      </p>
    )
  return (
    <ol className="relative flex flex-col gap-4 border-l pl-4">
      {contributions.map((c) => {
        const parts = Object.entries(c.features ?? {})
          .map(([k, v]) => LABEL[k]?.(v) ?? null)
          .filter(Boolean) as string[]
        return (
          <li key={c.event_id} className="relative flex flex-col gap-1">
            <span
              className="absolute top-1.5 -left-[21px] size-2 bg-primary"
              aria-hidden
            />
            <span className="flex flex-wrap items-baseline gap-x-3 text-sm">
              <span className="font-mono text-xs text-muted-foreground tabular-nums">
                {fmtTime(c.at)}
              </span>
              <span className="font-medium">
                {STATE[c.state] ?? c.state}:{" "}
                {BEHAVIOR[c.behavior] ?? c.behavior}
              </span>
              <span className="font-mono text-xs text-muted-foreground">
                {behaviorCode(c.behavior)}
              </span>
            </span>
            {parts.length > 0 && (
              <p className="text-sm text-muted-foreground">
                {parts.join("; ")}.
              </p>
            )}
            <span className="flex gap-4 text-xs text-muted-foreground tabular-nums">
              <span title="Độ tin cậy của giai đoạn hành vi">
                tin cậy {(c.confidence * 100).toFixed(0)}%
              </span>
              <span title="Tỷ số hợp lý log đóng góp vào xác suất hợp nhất">
                LLR {c.log_lr >= 0 ? "+" : ""}
                {c.log_lr.toFixed(2)}
              </span>
            </span>
          </li>
        )
      })}
    </ol>
  )
}
