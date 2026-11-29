"use client"

/**
 * Phát luồng camera từ trình duyệt (điện thoại/máy tính) vào MediaMTX bằng WebRTC-WHIP (P2.10).
 *
 * - Camera CHỈ bật khi người dùng bấm "Bắt đầu phát"; dừng là tắt camera ngay.
 * - Core cấp token phát ngắn hạn gắn đúng đường dẫn luồng của thiết bị; MediaMTX hỏi Core cho mọi lần phát.
 * - Edge Agent đọc luồng này như một camera RTSP thông thường (chế độ desk-cam/CBT hoặc camera phòng tạm thời).
 */
import {
  BroadcastIcon,
  StopCircleIcon,
  VideoCameraIcon,
} from "@phosphor-icons/react"
import { useQuery } from "@tanstack/react-query"
import { useParams } from "next/navigation"
import * as React from "react"

import { PageHeader, Panel } from "@/components/page-header"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Spinner } from "@/components/ui/spinner"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import { api, errorMessage, unwrap } from "@/lib/api/client"
import { useAuth } from "@/lib/auth"

type Publish = { token: string; whip_url: string; expires_in: number }
type State = "idle" | "starting" | "live" | "error"
type Live = {
  pc: RTCPeerConnection
  stream: MediaStream
  resource: string | null
  token: string
  timer: ReturnType<typeof setInterval> | null
}

const STATE: Record<
  State,
  { label: string; variant: "outline" | "ok" | "critical" | "medium" }
> = {
  idle: { label: "Chưa phát", variant: "outline" },
  starting: { label: "Đang kết nối", variant: "medium" },
  live: { label: "Đang phát", variant: "ok" },
  error: { label: "Lỗi", variant: "critical" },
}

/** Chờ thu thập ICE xong (mạng LAN — không trickle) hoặc hết thời gian chờ. */
function iceComplete(pc: RTCPeerConnection, ms: number): Promise<void> {
  if (pc.iceGatheringState === "complete") return Promise.resolve()
  return new Promise((resolve) => {
    const done = () => {
      if (pc.iceGatheringState === "complete") {
        pc.removeEventListener("icegatheringstatechange", done)
        resolve()
      }
    }
    pc.addEventListener("icegatheringstatechange", done)
    setTimeout(resolve, ms)
  })
}

export default function CapturePage() {
  const { deviceId } = useParams<{ deviceId: string }>()
  const { can } = useAuth()
  const devices = useQuery({
    queryKey: ["devices"],
    queryFn: () => unwrap(api.GET("/api/v1/devices")),
  })
  const device = devices.data?.find((d) => d.id === deviceId)
  const [facing, setFacing] = React.useState<"environment" | "user">(
    "environment"
  )
  const [state, setState] = React.useState<State>("idle")
  const [error, setError] = React.useState<string | null>(null)
  const [kbps, setKbps] = React.useState<number | null>(null)
  const preview = React.useRef<HTMLVideoElement>(null)
  const live = React.useRef<Live | null>(null)

  const stop = React.useCallback(async (next: State = "idle") => {
    const s = live.current
    live.current = null
    if (!s) return setState(next)
    if (s.timer) clearInterval(s.timer)
    for (const t of s.stream.getTracks()) t.stop() // tắt camera ngay
    s.pc.close()
    if (s.resource) {
      await fetch(s.resource, {
        method: "DELETE",
        headers: { Authorization: `Bearer ${s.token}` },
      }).catch(() => {})
    }
    if (preview.current) preview.current.srcObject = null
    setKbps(null)
    setState(next)
  }, [])

  React.useEffect(() => {
    return () => {
      void stop()
    }
  }, [stop])

  async function start() {
    setError(null)
    setState("starting")
    let stream: MediaStream | null = null
    let pc: RTCPeerConnection | null = null
    try {
      const pub = (await unwrap(
        api.POST("/api/v1/devices/{device_id}/publish-token", {
          params: { path: { device_id: deviceId } },
        })
      )) as unknown as Publish
      stream = await navigator.mediaDevices.getUserMedia({
        video: {
          facingMode: facing,
          width: { ideal: 1280 },
          height: { ideal: 720 },
          frameRate: { ideal: 15, max: 30 },
        },
        audio: false, // không thu âm — âm thanh chỉ phân tích tại Edge khi được bật riêng
      })
      if (preview.current) preview.current.srcObject = stream
      pc = new RTCPeerConnection()
      for (const track of stream.getVideoTracks()) {
        pc.addTransceiver(track, { direction: "sendonly", streams: [stream] })
      }
      await pc.setLocalDescription(await pc.createOffer())
      await iceComplete(pc, 3000)
      const res = await fetch(pub.whip_url, {
        method: "POST",
        headers: {
          "Content-Type": "application/sdp",
          Authorization: `Bearer ${pub.token}`,
        },
        body: pc.localDescription?.sdp ?? "",
      })
      if (res.status !== 201) {
        throw new Error(
          res.status === 401
            ? "Máy chủ media từ chối token phát (hết hạn hoặc sai thiết bị)."
            : `Máy chủ media trả lỗi ${res.status}.`
        )
      }
      const location = res.headers.get("Location")
      await pc.setRemoteDescription({ type: "answer", sdp: await res.text() })
      const current: Live = {
        pc,
        stream,
        token: pub.token,
        resource: location ? new URL(location, pub.whip_url).toString() : null,
        timer: null,
      }
      live.current = current
      pc.addEventListener("connectionstatechange", () => {
        if (pc?.connectionState === "connected") setState("live")
        if (
          pc?.connectionState === "failed" ||
          pc?.connectionState === "disconnected"
        ) {
          setError("Mất kết nối tới máy chủ media.")
          void stop("error")
        }
      })
      let last = { bytes: 0, at: performance.now() }
      current.timer = setInterval(async () => {
        const stats = await pc?.getStats()
        stats?.forEach((r) => {
          if (r.type === "outbound-rtp" && r.kind === "video") {
            const at = performance.now()
            const rate = ((r.bytesSent - last.bytes) * 8) / (at - last.at) // kbit/s
            last = { bytes: r.bytesSent, at }
            setKbps(Math.max(0, Math.round(rate)))
          }
        })
      }, 2000)
    } catch (e) {
      stream?.getTracks().forEach((t) => t.stop())
      pc?.close()
      if (preview.current) preview.current.srcObject = null
      setError(
        e instanceof DOMException && e.name === "NotAllowedError"
          ? "Trình duyệt chưa được cấp quyền dùng camera."
          : errorMessage(e)
      )
      setState("error")
    }
  }

  const busy = state === "starting"
  const on = state === "live" || state === "starting"
  return (
    <div className="flex flex-col gap-6 p-6">
      <PageHeader
        title="Phát camera từ trình duyệt"
        description={
          device
            ? `${device.name} — luồng ${device.stream_path ?? "(chưa đặt đường dẫn)"}`
            : "Điện thoại hoặc webcam máy tính dùng làm camera bàn thi (desk-cam) hoặc camera phòng tạm thời."
        }
      />
      {!can("device.manage") ? (
        <Alert>
          <AlertDescription>
            Cần quyền quản lý thiết bị để phát luồng.
          </AlertDescription>
        </Alert>
      ) : (
        <div className="grid gap-6 lg:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
          <Panel title="Xem trước">
            <div className="relative aspect-video w-full overflow-hidden border bg-black">
              <video
                ref={preview}
                autoPlay
                muted
                playsInline
                className="size-full object-contain"
                aria-label="Hình xem trước từ camera của thiết bị này"
              />
              {!on && (
                <div className="absolute inset-0 flex flex-col items-center justify-center gap-2 text-sm text-muted-foreground">
                  <VideoCameraIcon className="size-8" aria-hidden />
                  Camera đang tắt
                </div>
              )}
            </div>
          </Panel>
          <Panel title="Điều khiển">
            <div className="flex flex-col gap-4">
              <div className="flex items-center gap-2" role="status">
                <span className="text-sm text-muted-foreground">
                  Trạng thái
                </span>
                <Badge variant={STATE[state].variant}>
                  {STATE[state].label}
                </Badge>
                {kbps != null && state === "live" && (
                  <span className="font-mono text-xs text-muted-foreground tabular-nums">
                    {kbps} kbit/s
                  </span>
                )}
              </div>
              <ToggleGroup
                value={[facing]}
                onValueChange={(v) =>
                  v[0] && setFacing(v[0] as "environment" | "user")
                }
                variant="outline"
                aria-label="Chọn camera"
                disabled={on}
              >
                <ToggleGroupItem value="environment">
                  Camera sau
                </ToggleGroupItem>
                <ToggleGroupItem value="user">Camera trước</ToggleGroupItem>
              </ToggleGroup>
              {error && (
                <Alert variant="destructive" role="alert">
                  <AlertDescription>{error}</AlertDescription>
                </Alert>
              )}
              <div className="flex gap-2">
                {!on ? (
                  <Button
                    onClick={() => void start()}
                    disabled={!device?.stream_path}
                  >
                    <BroadcastIcon data-icon="inline-start" />
                    Bắt đầu phát
                  </Button>
                ) : (
                  <Button variant="outline" onClick={() => void stop()}>
                    {busy ? (
                      <Spinner data-icon="inline-start" />
                    ) : (
                      <StopCircleIcon data-icon="inline-start" />
                    )}
                    Dừng và tắt camera
                  </Button>
                )}
              </div>
              <p className="text-sm text-muted-foreground">
                Camera chỉ bật khi bạn bấm “Bắt đầu phát” và tắt ngay khi dừng
                hoặc rời trang. Không thu âm thanh. Hình đi thẳng tới máy chủ
                media trong trường; Edge Agent phân tích tại chỗ như mọi camera
                khác.
              </p>
            </div>
          </Panel>
        </div>
      )}
    </div>
  )
}
