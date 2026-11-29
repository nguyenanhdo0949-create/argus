"use client"

/**
 * Phát lại đồng bộ nhiều góc quay (P3.4): các clip của cùng một vụ việc (mỗi camera một clip, cắt từ đoạn ghi liên
 * tục tại Edge) đặt cạnh nhau trên MỘT trục thời gian theo giờ thực (`captured_from`).
 *
 * - Đồng hồ chung chạy bằng requestAnimationFrame; mỗi video bám theo đồng hồ (lệch > 0,3 s khi đang phát thì tua
 *   lại, khi dừng thì tua chính xác tới khung). Góc nào đang tải dữ liệu ⇒ đồng hồ chờ, các góc không lệch nhau.
 * - Ngoài khoảng ghi của một góc ⇒ góc đó dừng ở mép và ghi rõ "ngoài khoảng ghi".
 * - Điều khiển bằng nút, thanh thời gian (phím mũi tên), tốc độ 0,5× / 1× / 2×. Video tắt tiếng (clip chỉ có hình).
 */
import { PauseIcon, PlayIcon } from "@phosphor-icons/react"
import { useQuery } from "@tanstack/react-query"
import * as React from "react"

import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import { api, errorMessage, unwrap, type Schemas } from "@/lib/api/client"
import { fmtTime } from "@/lib/format"
import { cn } from "@/lib/utils"

type Ev = Schemas["EvidenceBrief"]
export type SyncClip = Ev & { captured_from: string; captured_to: string }

const ROLE_LABEL: Record<string, string> = {
  room_front: "Đầu phòng",
  room_back: "Cuối phòng",
  desk: "Bàn thi",
}
const RATES = ["0.5", "1", "2"] as const
type Rate = (typeof RATES)[number]

/** Clip đủ điều kiện phát đồng bộ: video đã xác minh toàn vẹn, có mốc thời gian. */
export function isSyncClip(e: Ev): e is SyncClip {
  return (
    e.kind === "clip" &&
    e.mime.startsWith("video/") &&
    (e.status === "VERIFIED" || e.status === "SEALED") &&
    !!e.captured_from &&
    !!e.captured_to
  )
}

/** Độ dài clip theo mốc thu thập (giây) — dùng khi trình duyệt chưa đọc xong siêu dữ liệu video */
const length = (c: SyncClip) =>
  (Date.parse(c.captured_to) - Date.parse(c.captured_from)) / 1000

const seconds = (v: number) =>
  v.toLocaleString("vi-VN", {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  })

export function SyncPlayback({ clips }: { clips: SyncClip[] }) {
  const start = Math.min(...clips.map((c) => Date.parse(c.captured_from)))
  const end = Math.max(...clips.map((c) => Date.parse(c.captured_to)))
  const span = Math.max(0.1, (end - start) / 1000)
  const offset = React.useCallback(
    (c: SyncClip) => (Date.parse(c.captured_from) - start) / 1000,
    [start]
  )
  const [t, setT] = React.useState(0)
  const [playing, setPlaying] = React.useState(false)
  const [rate, setRate] = React.useState<Rate>("1")
  const [waiting, setWaiting] = React.useState(false)
  const clock = React.useRef(0)
  const videos = React.useRef(new Map<string, HTMLVideoElement>())

  const seek = React.useCallback(
    (v: number) => {
      clock.current = Math.min(span, Math.max(0, v))
      setT(clock.current)
    },
    [span]
  )

  // Đồng hồ chung
  React.useEffect(() => {
    if (!playing) return
    let raf = 0
    let last = performance.now()
    const tick = (now: number) => {
      const dt = ((now - last) / 1000) * Number(rate)
      last = now
      const busy = clips.some((c) => {
        const v = videos.current.get(c.id)
        const local = clock.current - offset(c)
        const dur = v && Number.isFinite(v.duration) ? v.duration : length(c)
        return !!v && local >= 0 && local < dur && v.readyState < 3
      })
      setWaiting(busy)
      if (!busy) {
        clock.current = Math.min(span, clock.current + dt)
        setT(clock.current)
        if (clock.current >= span) {
          setPlaying(false)
          return
        }
      }
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [playing, rate, span, clips, offset])

  // Mỗi video bám theo đồng hồ chung
  React.useEffect(() => {
    for (const c of clips) {
      const v = videos.current.get(c.id)
      if (!v) continue
      const dur = Number.isFinite(v.duration) ? v.duration : length(c)
      const local = t - offset(c)
      v.playbackRate = Number(rate)
      if (local < 0 || local > dur) {
        if (!v.paused) v.pause()
        const edge = local < 0 ? 0 : dur
        if (Math.abs(v.currentTime - edge) > 0.05) v.currentTime = edge
        continue
      }
      if (Math.abs(v.currentTime - local) > (playing ? 0.3 : 0.05))
        v.currentTime = local
      if (playing && v.paused) void v.play().catch(() => setPlaying(false))
      if (!playing && !v.paused) v.pause()
    }
  }, [t, playing, rate, clips, offset])

  const toggle = () => {
    if (!playing && clock.current >= span) seek(0)
    setPlaying((p) => !p)
  }

  return (
    <section
      className="flex flex-col gap-3"
      aria-label={`Phát đồng bộ ${clips.length} góc quay`}
    >
      <div className="grid gap-2 md:grid-cols-2">
        {clips.map((c) => {
          const local = t - offset(c)
          const outside = local < 0 || local > length(c)
          return (
            <SyncTile
              key={c.id}
              clip={c}
              outside={outside}
              register={(el) => {
                if (el) videos.current.set(c.id, el)
                else videos.current.delete(c.id)
              }}
            />
          )
        })}
      </div>
      <div className="bg-instrument flex flex-col gap-2 border p-3">
        <input
          type="range"
          min={0}
          max={span}
          step={0.1}
          value={t}
          onChange={(e) => {
            setPlaying(false)
            seek(Number(e.target.value))
          }}
          aria-label="Mốc thời gian"
          aria-valuetext={`${fmtTime(start + t * 1000)}, giây ${seconds(t)} trên ${seconds(span)}`}
          className="w-full accent-primary"
        />
        <div className="flex flex-wrap items-center gap-2">
          <Button size="sm" onClick={toggle}>
            {playing ? (
              <PauseIcon data-icon="inline-start" weight="fill" />
            ) : (
              <PlayIcon data-icon="inline-start" weight="fill" />
            )}
            {playing ? "Tạm dừng" : "Phát đồng bộ"}
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={() => seek(clock.current - 1)}
          >
            Lùi 1 s
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={() => seek(clock.current + 1)}
          >
            Tới 1 s
          </Button>
          <ToggleGroup
            value={[rate]}
            onValueChange={(v) => v[0] && setRate(v[0] as Rate)}
            variant="outline"
            size="sm"
            aria-label="Tốc độ phát"
          >
            {RATES.map((r) => (
              <ToggleGroupItem key={r} value={r}>
                {r.replace(".", ",")}×
              </ToggleGroupItem>
            ))}
          </ToggleGroup>
          <p
            className="ml-auto font-mono text-sm tabular-nums"
            aria-live="off"
            data-testid="sync-clock"
          >
            {fmtTime(start + t * 1000)}
            <span className="text-muted-foreground">
              {" "}
              · {seconds(t)} / {seconds(span)} s
            </span>
          </p>
        </div>
        {waiting && (
          <p className="text-xs text-muted-foreground" role="status">
            Đang tải dữ liệu góc quay — đồng hồ chờ để các góc không lệch nhau.
          </p>
        )}
      </div>
    </section>
  )
}

function SyncTile({
  clip,
  outside,
  register,
}: {
  clip: SyncClip
  outside: boolean
  register: (el: HTMLVideoElement | null) => void
}) {
  const url = useQuery({
    queryKey: ["evidence-url", clip.id],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/evidence/{evidence_id}/url", {
          params: { path: { evidence_id: clip.id } },
        })
      ),
    staleTime: 60_000,
  })
  const name =
    clip.camera_name ??
    (clip.camera_id ? `cam ${clip.camera_id.slice(0, 8)}` : "Camera")
  const role = clip.camera_role ? ROLE_LABEL[clip.camera_role] : undefined
  return (
    <figure className="flex flex-col gap-1">
      <div className="relative aspect-video overflow-hidden border bg-black">
        {url.isLoading ? (
          <Skeleton className="size-full" />
        ) : url.data ? (
          <video
            ref={register}
            src={url.data.url}
            muted
            playsInline
            preload="auto"
            className={cn(
              "size-full object-contain transition-opacity",
              outside && "opacity-40"
            )}
            aria-label={`Góc quay ${name}`}
          >
            <track kind="captions" />
          </video>
        ) : (
          <p className="flex size-full items-center justify-center px-4 text-center text-sm text-muted-foreground">
            {url.error ? errorMessage(url.error) : "Không tải được clip"}
          </p>
        )}
        {outside && url.data && (
          <p className="absolute inset-x-0 bottom-0 bg-background/80 px-2 py-1 text-xs">
            Ngoài khoảng ghi của góc này
          </p>
        )}
      </div>
      <figcaption className="flex flex-wrap gap-x-3 text-xs text-muted-foreground">
        <span className="font-medium text-foreground">{name}</span>
        {role && <span>{role}</span>}
        <span className="tabular-nums">
          {fmtTime(clip.captured_from)}–{fmtTime(clip.captured_to)}
        </span>
      </figcaption>
    </figure>
  )
}
