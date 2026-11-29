/**
 * PWA giám thị khi mạng phòng thi chập chờn (P3.9).
 *
 * - `useOnline`: trạng thái mạng của trình duyệt.
 * - Hàng đợi thao tác (tiếp nhận / xác nhận / bỏ qua) bấm khi mất mạng: lưu TẠM trên máy giám thị, tự gửi khi có
 *   mạng theo đúng thứ tự, xóa ngay sau khi gửi xong. Không lưu dữ liệu vụ việc hay thí sinh — chỉ mã vụ việc + thao tác.
 * - `useWakeLock`: giữ màn hình sáng trong ca trực (thay cho thông báo đẩy qua dịch vụ Internet — ADR-0021).
 */
import * as React from "react"

export type QueuedAction = {
  incidentId: string
  action: "acknowledge" | "confirm" | "dismiss"
  notes?: string
  witnessed?: boolean
  at: string
}

const KEY = "argus.proctor.pending"

export function loadQueue(): QueuedAction[] {
  if (typeof window === "undefined") return []
  try {
    const v = JSON.parse(window.localStorage.getItem(KEY) ?? "[]")
    return Array.isArray(v) ? (v as QueuedAction[]) : []
  } catch {
    return []
  }
}

export function saveQueue(q: QueuedAction[]): void {
  try {
    if (q.length) window.localStorage.setItem(KEY, JSON.stringify(q))
    else window.localStorage.removeItem(KEY)
  } catch {
    /* chế độ riêng tư / bộ nhớ bị chặn: hàng đợi chỉ còn trong phiên */
  }
}

/** Lỗi do mạng (fetch không tới được máy chủ) — khác lỗi nghiệp vụ do máy chủ trả về. */
export function isNetworkError(e: unknown): boolean {
  return e instanceof TypeError
}

function subscribeOnline(cb: () => void): () => void {
  window.addEventListener("online", cb)
  window.addEventListener("offline", cb)
  return () => {
    window.removeEventListener("online", cb)
    window.removeEventListener("offline", cb)
  }
}

export function useOnline(): boolean {
  return React.useSyncExternalStore(
    subscribeOnline,
    () => navigator.onLine,
    () => true
  )
}

type Sentinel = { release: () => Promise<void> }

export function useWakeLock() {
  const [on, setOn] = React.useState(false)
  const lock = React.useRef<Sentinel | null>(null)
  const supported = typeof navigator !== "undefined" && "wakeLock" in navigator

  React.useEffect(() => {
    if (!on || !supported) return
    let stopped = false
    const nav = navigator as Navigator & {
      wakeLock: { request: (t: "screen") => Promise<Sentinel> }
    }
    const acquire = async () => {
      try {
        const s = await nav.wakeLock.request("screen")
        if (stopped) await s.release()
        else lock.current = s
      } catch {
        /* pin yếu / trình duyệt từ chối — giữ nguyên, thử lại khi quay lại trang */
      }
    }
    const onVisible = () => {
      if (document.visibilityState === "visible") void acquire()
    }
    void acquire()
    document.addEventListener("visibilitychange", onVisible)
    return () => {
      stopped = true
      document.removeEventListener("visibilitychange", onVisible)
      void lock.current?.release().catch(() => {})
      lock.current = null
    }
  }, [on, supported])

  return { on, supported, toggle: () => setOn((v) => !v) }
}
