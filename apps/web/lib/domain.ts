/** Từ vựng nghiệp vụ dùng chung cho giao diện (khớp argus_contracts). */

export type Severity = "LOW" | "MEDIUM" | "HIGH" | "CRITICAL"

export const SEVERITY: Record<
  Severity,
  { label: string; rank: number; tone: string; dot: string }
> = {
  LOW: {
    label: "Thấp",
    rank: 0,
    tone: "text-sev-low-text border-sev-low/40 bg-sev-low/10",
    dot: "bg-sev-low",
  },
  MEDIUM: {
    label: "Trung bình",
    rank: 1,
    tone: "text-sev-medium-text border-sev-medium/40 bg-sev-medium/10",
    dot: "bg-sev-medium",
  },
  HIGH: {
    label: "Cao",
    rank: 2,
    tone: "text-sev-high-text border-sev-high/40 bg-sev-high/10",
    dot: "bg-sev-high",
  },
  CRITICAL: {
    label: "Nghiêm trọng",
    rank: 3,
    tone: "text-sev-critical-text border-sev-critical/50 bg-sev-critical/12",
    dot: "bg-sev-critical",
  },
}

export function severityOf(s: string): Severity {
  return (s in SEVERITY ? s : "LOW") as Severity
}

export const BEHAVIOR: Record<string, string> = {
  V01_IDENTITY_MISMATCH: "Thi hộ / sai danh tính",
  V02_ABSENCE: "Rời chỗ không phép",
  V03_EXTRA_PERSON: "Người lạ trong vùng ghế",
  V04_PHONE_USE: "Sử dụng điện thoại",
  V05_WEARABLE: "Thiết bị đeo thông minh",
  V06_EARPIECE: "Tai nghe siêu nhỏ",
  V07_NOTES: "Tài liệu, phao",
  V08_LOOKING_AT_NEIGHBOR: "Nhìn bài người khác",
  V09_TALKING: "Trao đổi, thì thầm",
  V10_PASSING_OBJECT: "Chuyền tài liệu/vật",
  V11_SIGNALING: "Ra ám hiệu",
  V12_PHOTO_OF_EXAM: "Chụp đề đưa ra ngoài",
  V13_DIGITAL_VIOLATION: "Gian lận trên máy thi",
  V14_KEYSTROKE_ANOMALY: "Người khác làm thay trên máy",
  V15_SECOND_VOICE: "Giọng nói thứ hai",
  V16_CAMERA_TAMPER: "Phá hoại camera",
  V17_COLLUSION: "Thông đồng (hậu kiểm)",
  V18_RF_ANOMALY: "Phát sóng vô tuyến bất thường",
}

export function behaviorCode(b: string) {
  return b.slice(0, 3)
}

export const INCIDENT_STATUS: Record<
  string,
  { label: string; active: boolean }
> = {
  OPEN: { label: "Mới", active: true },
  ACKNOWLEDGED: { label: "Đã tiếp nhận", active: true },
  ESCALATED: { label: "Đã chuyển cấp", active: true },
  CONFIRMED: { label: "Đã xác nhận", active: false },
  DISMISSED: { label: "Đã bỏ qua", active: false },
  MERGED: { label: "Đã gộp", active: false },
  DECIDED: { label: "Đã quyết định", active: false },
  APPEALED: { label: "Đang khiếu nại", active: false },
  UPHELD: { label: "Giữ nguyên", active: false },
  OVERTURNED: { label: "Đã hủy bỏ", active: false },
  CLOSED: { label: "Đã đóng", active: false },
}

export const SESSION_STATUS: Record<string, { label: string; tone: string }> = {
  DRAFT: { label: "Nháp", tone: "text-muted-foreground" },
  SCHEDULED: { label: "Đã lên lịch", tone: "text-info" },
  CHECK_IN: { label: "Đang điểm danh", tone: "text-info" },
  IN_PROGRESS: { label: "Đang thi", tone: "text-ok" },
  PAUSED: { label: "Tạm dừng", tone: "text-sev-medium" },
  ENDED: { label: "Đã kết thúc", tone: "text-muted-foreground" },
  SEALED: { label: "Đã niêm phong", tone: "text-primary" },
  ARCHIVED: { label: "Đã lưu trữ", tone: "text-muted-foreground" },
  CANCELLED: { label: "Đã hủy", tone: "text-muted-foreground" },
}

/** Hành động chuyển trạng thái ca thi hợp lệ (khớp SESSION_ACTIONS ở Core) */
export const SESSION_ACTIONS: Record<
  string,
  {
    label: string
    from: string[]
    danger?: boolean
    perm: "exam.plan" | "session.operate" | "session.seal"
  }
> = {
  schedule: { label: "Lên lịch", from: ["DRAFT"], perm: "exam.plan" },
  open_checkin: {
    label: "Mở điểm danh",
    from: ["SCHEDULED"],
    perm: "session.operate",
  },
  start: {
    label: "Bắt đầu thi",
    from: ["SCHEDULED", "CHECK_IN"],
    perm: "session.operate",
  },
  pause: { label: "Tạm dừng", from: ["IN_PROGRESS"], perm: "session.operate" },
  resume: { label: "Tiếp tục", from: ["PAUSED"], perm: "session.operate" },
  end: {
    label: "Kết thúc ca thi",
    from: ["IN_PROGRESS", "PAUSED"],
    danger: true,
    perm: "session.operate",
  },
  seal: {
    label: "Niêm phong bằng chứng",
    from: ["ENDED"],
    danger: true,
    perm: "session.seal",
  },
  archive: { label: "Lưu trữ", from: ["SEALED"], perm: "exam.plan" },
  cancel: {
    label: "Hủy ca thi",
    from: ["DRAFT", "SCHEDULED"],
    danger: true,
    perm: "exam.plan",
  },
}

export const FAMILY: Record<string, string> = {
  IDENTITY: "Danh tính",
  PRESENCE: "Hiện diện",
  DEVICE: "Thiết bị",
  MATERIAL: "Tài liệu",
  ATTENTION: "Chú ý",
  COMMUNICATION: "Trao đổi",
  DIGITAL: "Số",
  TAMPER: "Phá hoại",
  POST_EXAM: "Hậu kiểm",
}

export const ROLE: Record<string, string> = {
  ORG_ADMIN: "Quản trị tổ chức",
  EXAM_COORDINATOR: "Điều phối khảo thí",
  CHIEF_PROCTOR: "Trưởng điểm thi",
  PROCTOR: "Giám thị",
  REVIEWER: "Hội đồng xét",
  AUDITOR: "Thanh tra",
}

/** Thang rủi ro tuần tự (thấp → cao) cho sơ đồ ghế: trộn màu theo P_c */
export function riskColor(p: number): string {
  const v = Math.max(0, Math.min(1, p))
  if (v < 0.15) return "color-mix(in oklab, var(--muted) 100%, transparent)"
  if (v < 0.35)
    return `color-mix(in oklab, var(--sev-low) ${Math.round(30 + v * 120)}%, var(--muted))`
  if (v < 0.5) return "color-mix(in oklab, var(--sev-medium) 55%, var(--muted))"
  if (v < 0.75) return "color-mix(in oklab, var(--sev-high) 70%, var(--muted))"
  return "var(--sev-critical)"
}
