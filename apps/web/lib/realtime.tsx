"use client"

/**
 * Kênh realtime tới Core (WebSocket có xác thực, ABAC từng kênh — xem argus_api/realtime.py).
 * - Tự kết nối lại theo lũy thừa có nhiễu; tự đăng ký lại các kênh đang dùng.
 * - Đếm tham chiếu kênh: nhiều component cùng nghe "alerts" chỉ tạo một đăng ký.
 * - Sự kiện vụ việc làm mới cache TanStack Query liên quan ⇒ mọi bảng/sơ đồ tự cập nhật.
 */
import { useQueryClient } from "@tanstack/react-query"
import * as React from "react"

import { getAccessToken, refreshAccessToken } from "@/lib/api/client"
import { useAuth } from "@/lib/auth"

export type LinkState = "offline" | "connecting" | "live"
export type RtMessage = {
  channel: string
  data: { type?: string; [k: string]: unknown }
}
type Listener = (m: RtMessage) => void

type Ctx = {
  state: LinkState
  subscribe: (channel: string, fn: Listener) => () => void
}

const RealtimeContext = React.createContext<Ctx | null>(null)

function wsUrl() {
  const env = process.env.NEXT_PUBLIC_ARGUS_WS_URL
  if (env) return env
  const { protocol, hostname, port } = window.location
  if (port === "3000") return `ws://${hostname}:8000/api/v1/ws` // dev: Next ở :3000, Core ở :8000
  return `${protocol === "https:" ? "wss" : "ws"}://${window.location.host}/api/v1/ws`
}

export function RealtimeProvider({ children }: { children: React.ReactNode }) {
  const { status, user } = useAuth()
  // Phiên bị hạn chế (mật khẩu tạm / chưa bật MFA bắt buộc): Core từ chối kênh realtime ⇒ không kết nối
  const restricted =
    !!user && (user.must_change_password || user.mfa_setup_required)
  const qc = useQueryClient()
  const [state, setState] = React.useState<LinkState>("offline")
  const listeners = React.useRef(new Map<string, Set<Listener>>())
  const sock = React.useRef<WebSocket | null>(null)

  const send = React.useCallback((msg: object) => {
    const ws = sock.current
    if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(msg))
  }, [])

  React.useEffect(() => {
    if (status !== "authenticated" || restricted) return
    let stopped = false
    let attempt = 0
    let timer: ReturnType<typeof setTimeout> | null = null

    const connect = () => {
      if (stopped) return
      setState("connecting")
      const ws = new WebSocket(wsUrl())
      sock.current = ws
      ws.onopen = () =>
        ws.send(JSON.stringify({ type: "auth", token: getAccessToken() ?? "" }))
      ws.onmessage = (ev) => {
        let msg: {
          type?: string
          channel?: string
          data?: RtMessage["data"]
          error?: string
        }
        try {
          msg = JSON.parse(String(ev.data))
        } catch {
          return
        }
        if (msg.type === "ready") {
          attempt = 0
          setState("live")
          for (const ch of listeners.current.keys())
            ws.send(JSON.stringify({ type: "subscribe", channel: ch }))
        } else if (msg.type === "event" && msg.channel && msg.data) {
          const m = { channel: msg.channel, data: msg.data }
          const kind = String(msg.data.type ?? "")
          if (kind.startsWith("incident.")) {
            void qc.invalidateQueries({ queryKey: ["incidents"] })
            void qc.invalidateQueries({ queryKey: ["queue"] })
          }
          listeners.current.get(msg.channel)?.forEach((fn) => fn(m))
        } else if (msg.type === "error" && msg.error === "unauthorized") {
          void refreshAccessToken()
        }
      }
      ws.onclose = () => {
        sock.current = null
        if (stopped) return
        setState("offline")
        attempt += 1
        const delay =
          Math.min(30_000, 1000 * 2 ** Math.min(attempt, 5)) *
          (0.75 + Math.random() / 2)
        timer = setTimeout(connect, delay)
      }
    }
    connect()
    return () => {
      stopped = true
      if (timer) clearTimeout(timer)
      sock.current?.close()
      sock.current = null
      setState("offline")
    }
  }, [status, restricted, qc])

  const subscribe = React.useCallback(
    (channel: string, fn: Listener) => {
      let set = listeners.current.get(channel)
      if (!set) {
        set = new Set()
        listeners.current.set(channel, set)
        send({ type: "subscribe", channel })
      }
      set.add(fn)
      return () => {
        const s = listeners.current.get(channel)
        if (!s) return
        s.delete(fn)
        if (s.size === 0) {
          listeners.current.delete(channel)
          send({ type: "unsubscribe", channel })
        }
      }
    },
    [send]
  )

  const value = React.useMemo(() => ({ state, subscribe }), [state, subscribe])
  return (
    <RealtimeContext.Provider value={value}>
      {children}
    </RealtimeContext.Provider>
  )
}

export function useRealtime() {
  const ctx = React.useContext(RealtimeContext)
  if (!ctx) throw new Error("useRealtime phải nằm trong RealtimeProvider")
  return ctx
}

/** Nghe một kênh; `fn` luôn là bản mới nhất (không cần useCallback ở nơi gọi). */
export function useChannel(channel: string | null, fn: Listener) {
  const { subscribe } = useRealtime()
  const ref = React.useRef(fn)
  React.useEffect(() => {
    ref.current = fn
  })
  React.useEffect(() => {
    if (!channel) return
    return subscribe(channel, (m) => ref.current(m))
  }, [channel, subscribe])
}
