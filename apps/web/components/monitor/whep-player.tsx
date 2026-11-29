"use client"

/**
 * Trình phát WebRTC (WHEP) cho luồng camera qua MediaMTX — độ trễ < 1 giây, không plugin.
 * Token phát ngắn hạn do Core cấp cho đúng các path của phòng (ABAC theo khung giờ trực).
 */
import { VideoCameraSlashIcon } from "@phosphor-icons/react"
import * as React from "react"

import { Spinner } from "@/components/ui/spinner"
import { cn } from "@/lib/utils"

type State = "connecting" | "playing" | "offline" | "error"

export function WhepPlayer({
  url,
  token,
  title,
  className,
}: {
  url: string
  token: string
  title: string
  className?: string
}) {
  const video = React.useRef<HTMLVideoElement>(null)
  const [state, setState] = React.useState<State>("connecting")
  const [attempt, setAttempt] = React.useState(0)

  React.useEffect(() => {
    let pc: RTCPeerConnection | null = new RTCPeerConnection()
    let cancelled = false
    let retry: ReturnType<typeof setTimeout> | null = null
    const schedule = (s: State) => {
      if (cancelled) return
      setState(s)
      retry = setTimeout(
        () => setAttempt((a) => a + 1),
        Math.min(30_000, 3000 * 2 ** Math.min(attempt, 3))
      )
    }
    ;(async () => {
      try {
        pc!.addTransceiver("video", { direction: "recvonly" })
        pc!.ontrack = (e) => {
          if (video.current && e.streams[0]) {
            video.current.srcObject = e.streams[0]
            setState("playing")
          }
        }
        pc!.onconnectionstatechange = () => {
          if (pc && ["failed", "disconnected"].includes(pc.connectionState))
            schedule("offline")
        }
        await pc!.setLocalDescription(await pc!.createOffer())
        await new Promise<void>((resolve) => {
          if (!pc || pc.iceGatheringState === "complete") return resolve()
          const t = setTimeout(resolve, 1500)
          pc.addEventListener("icegatheringstatechange", () => {
            if (pc?.iceGatheringState === "complete") {
              clearTimeout(t)
              resolve()
            }
          })
        })
        const res = await fetch(url, {
          method: "POST",
          headers: {
            "Content-Type": "application/sdp",
            Authorization: `Bearer ${token}`,
          },
          body: pc!.localDescription?.sdp ?? "",
        })
        if (!res.ok) return schedule(res.status === 404 ? "offline" : "error")
        await pc!.setRemoteDescription({
          type: "answer",
          sdp: await res.text(),
        })
      } catch {
        schedule("offline")
      }
    })()
    return () => {
      cancelled = true
      if (retry) clearTimeout(retry)
      pc?.close()
      pc = null
    }
  }, [url, token, attempt])

  return (
    <div
      className={cn(
        "relative flex aspect-video items-center justify-center overflow-hidden border bg-black",
        className
      )}
    >
      <video
        ref={video}
        autoPlay
        muted
        playsInline
        className={cn(
          "size-full object-contain",
          state !== "playing" && "hidden"
        )}
        aria-label={title}
      />
      {state !== "playing" && (
        <div className="flex flex-col items-center gap-2 px-4 text-center text-sm text-muted-foreground">
          {state === "connecting" ? (
            <Spinner />
          ) : (
            <VideoCameraSlashIcon className="size-6" aria-hidden />
          )}
          <span>
            {state === "connecting"
              ? "Đang kết nối luồng…"
              : state === "offline"
                ? "Camera chưa phát luồng — tự thử lại"
                : "Không được phép xem luồng này"}
          </span>
        </div>
      )}
      <span className="absolute top-2 left-2 bg-background/80 px-1.5 py-0.5 font-mono text-xs">
        {title}
      </span>
      {state === "playing" && (
        <span className="absolute top-2 right-2 flex items-center gap-1 bg-sev-critical px-1.5 py-0.5 text-xs font-medium text-background">
          trực tiếp
        </span>
      )}
    </div>
  )
}
