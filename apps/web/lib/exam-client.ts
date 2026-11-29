/**
 * Ứng dụng thi trên trình duyệt (CBT/Remote, chế độ "nhẹ"): token phiên thi, telemetry, nhịp gõ phím.
 *
 * Quyền riêng tư — chỉ gửi SIÊU DỮ LIỆU: loại sự kiện, thời điểm, thời lượng, số ký tự dán; nhịp gõ chỉ
 * là thống kê thời gian (giữ phím/khoảng giữa hai phím), KHÔNG ghi phím nào được gõ, không chụp màn hình.
 * Token phiên thi nhận qua phần "#t=…" của URL (không gửi lên máy chủ, không lưu lịch sử), giữ trong
 * sessionStorage của tab và xóa khỏi thanh địa chỉ ngay.
 */
import createClient, { type Middleware } from "openapi-fetch"

import type { components, paths } from "./api/schema"

export type ExamMe = components["schemas"]["ExamClientMe"]
export type TelemetryKind = components["schemas"]["TelemetryEvent"]["kind"]
type TelemetryEvent = components["schemas"]["TelemetryEvent"]

const TOKEN_KEY = "argus.exam.token"
let token: string | null = null

export function readExamToken(): string | null {
  if (typeof window === "undefined") return null
  const m = /(?:^|[#&])t=([A-Za-z0-9._-]+)/.exec(window.location.hash)
  if (m) {
    token = m[1]
    try {
      sessionStorage.setItem(TOKEN_KEY, token)
    } catch {
      /* chế độ riêng tư: chỉ giữ trong bộ nhớ */
    }
    return token // phần "#t=…" được xóa khỏi thanh địa chỉ bởi stripTokenFromUrl() (sau render)
  }
  try {
    token = sessionStorage.getItem(TOKEN_KEY)
  } catch {
    token = null
  }
  return token
}

/** Gọi trong effect (không gọi lúc render: router của Next theo dõi history). */
export function stripTokenFromUrl() {
  if (/(?:^|[#&])t=/.test(window.location.hash))
    history.replaceState(history.state, "", window.location.pathname)
}

export function clearExamToken() {
  token = null
  try {
    sessionStorage.removeItem(TOKEN_KEY)
  } catch {
    /* bỏ qua */
  }
}

const bearer: Middleware = {
  onRequest({ request }) {
    if (token) request.headers.set("Authorization", `Bearer ${token}`)
    return request
  },
}

export const examApi = createClient<paths>({ baseUrl: "" })
examApi.use(bearer)

/** Hàng đợi telemetry: gom theo lô, gửi mỗi 5 s; mất mạng thì giữ lại (tối đa 500) và thử lại lùi dần. */
export class TelemetryQueue {
  private q: TelemetryEvent[] = []
  private timer: ReturnType<typeof setInterval> | null = null
  private backoffUntil = 0
  private failures = 0
  private listeners = new Set<(ok: boolean) => void>()

  /** Theo dõi trạng thái gửi (true = vừa gửi được, false = đang lỗi mạng); trả về hàm hủy. */
  subscribe(fn: (ok: boolean) => void): () => void {
    this.listeners.add(fn)
    return () => this.listeners.delete(fn)
  }

  private emit(ok: boolean) {
    for (const fn of this.listeners) fn(ok)
  }

  push(
    kind: TelemetryKind,
    data: Record<string, string | number | boolean> = {},
    durationMs?: number,
    at: Date = new Date()
  ) {
    this.q.push({
      kind,
      at: at.toISOString(),
      duration_ms:
        durationMs === undefined ? null : Math.max(0, Math.round(durationMs)),
      data: { source: "exam_client", client_version: "web-1", ...data },
    })
    if (this.q.length > 500) this.q.splice(0, this.q.length - 500)
    if (this.q.length >= 20) void this.flush()
  }

  start() {
    this.timer ??= setInterval(() => void this.flush(), 5000)
  }

  stop() {
    if (this.timer) clearInterval(this.timer)
    this.timer = null
  }

  async flush() {
    if (!this.q.length || Date.now() < this.backoffUntil) return
    const batch = this.q.slice(0, 200)
    try {
      const { response } = await examApi.POST("/api/v1/telemetry", {
        body: { events: batch },
      })
      if (response.ok || response.status === 422) {
        this.q.splice(0, batch.length) // 422 = lô hỏng: bỏ để không kẹt hàng đợi
        this.failures = 0
        this.emit(true)
        return
      }
      throw new Error(String(response.status))
    } catch {
      this.failures += 1
      this.backoffUntil =
        Date.now() + Math.min(60_000, 2000 * 2 ** this.failures)
      this.emit(false)
    }
  }
}

const median = (xs: number[]) => {
  if (!xs.length) return Number.NaN
  const s = [...xs].sort((a, b) => a - b)
  const m = s.length >> 1
  return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2
}

const mad = (xs: number[]) => {
  const m = median(xs)
  return median(xs.map((x) => Math.abs(x - m)))
}

export type KeystrokeWindow = {
  n: number
  dwellMs: number
  flightMs: number
  anomaly: number
}

/**
 * Hồ sơ nhịp gõ: thời gian giữ phím (dwell) và khoảng giữa hai lần nhấn (flight), thang log.
 * Nền = 40 lần gõ đầu ca; mỗi cửa sổ 60 s so với nền bằng z mạnh (trung vị, MAD):
 * D = √((z_dwell² + z_flight²)/2), anomaly = 1 − e^(−max(0, D − 2)/2) ∈ [0, 1).
 * Core coi anomaly ≥ 0,8 (D ≥ ~5,2) là bằng chứng "người khác gõ thay" (V14, hành vi mềm).
 * Ghi chú: với bài trắc nghiệm, số lần gõ ít ⇒ tín hiệu yếu; hữu ích hơn ở bài tự luận/lập trình.
 */
export class KeystrokeProfiler {
  private down = new Map<string, number>()
  private lastDown: number | null = null
  private dwell: number[] = []
  private flight: number[] = []
  private base: { dwell: number[]; flight: number[] } = {
    dwell: [],
    flight: [],
  }
  private baseReady = false
  static readonly BASE_N = 40

  keydown(e: KeyboardEvent) {
    if (
      e.repeat ||
      ["Shift", "Control", "Alt", "Meta", "CapsLock", "Tab"].includes(e.key)
    )
      return
    const t = e.timeStamp
    this.down.set(e.code, t)
    if (this.lastDown !== null) {
      const f = t - this.lastDown
      if (f > 20 && f < 2000) this.record("flight", f)
    }
    this.lastDown = t
  }

  keyup(e: KeyboardEvent) {
    const t0 = this.down.get(e.code)
    if (t0 === undefined) return
    this.down.delete(e.code)
    const d = e.timeStamp - t0
    if (d > 10 && d < 1000) this.record("dwell", d)
  }

  private record(kind: "dwell" | "flight", ms: number) {
    const v = Math.log(ms)
    if (!this.baseReady) {
      this.base[kind].push(v)
      if (
        this.base.dwell.length >= KeystrokeProfiler.BASE_N &&
        this.base.flight.length >= KeystrokeProfiler.BASE_N
      )
        this.baseReady = true
      return
    }
    ;(kind === "dwell" ? this.dwell : this.flight).push(v)
  }

  /** Lấy và xóa cửa sổ hiện tại; null nếu chưa đủ nền hoặc cửa sổ < 15 lần gõ. */
  takeWindow(): KeystrokeWindow | null {
    if (!this.baseReady || this.dwell.length < 15 || this.flight.length < 15)
      return null
    const z = (cur: number[], base: number[]) =>
      (median(cur) - median(base)) /
      ((1.4826 * mad(base)) / Math.sqrt(cur.length) + 0.05)
    const zd = z(this.dwell, this.base.dwell)
    const zf = z(this.flight, this.base.flight)
    const d = Math.sqrt((zd * zd + zf * zf) / 2)
    const w = {
      n: this.dwell.length,
      dwellMs: Math.round(Math.exp(median(this.dwell))),
      flightMs: Math.round(Math.exp(median(this.flight))),
      anomaly:
        Math.round((1 - Math.exp(-Math.max(0, d - 2) / 2)) * 1000) / 1000,
    }
    this.dwell = []
    this.flight = []
    return w
  }
}

/** Màn hình mở rộng (Window Management API — Chromium); null = trình duyệt không cho biết. */
export function isExtendedScreen(): boolean | null {
  const s = window.screen as Screen & { isExtended?: boolean }
  return typeof s.isExtended === "boolean" ? s.isExtended : null
}
