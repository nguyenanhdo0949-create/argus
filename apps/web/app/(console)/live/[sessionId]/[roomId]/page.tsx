"use client"

import { useQuery } from "@tanstack/react-query"
import { useParams, useSearchParams } from "next/navigation"
import * as React from "react"

import { IncidentFeed } from "@/components/monitor/incident-feed"
import { SeatDetail } from "@/components/monitor/seat-detail"
import { SessionClock } from "@/components/monitor/session-clock"
import {
  SeatLegend,
  SeatMap,
  seatStates,
  type SeatState,
} from "@/components/monitor/seat-map"
import { WhepPlayer } from "@/components/monitor/whep-player"
import { Alert, AlertDescription } from "@/components/ui/alert"
import { Skeleton } from "@/components/ui/skeleton"
import { useNow } from "@/hooks/use-now"
import { api, errorMessage, unwrap } from "@/lib/api/client"
import { useAuth } from "@/lib/auth"
import { useActiveIncidents, useSeatPlan } from "@/lib/queries"
import { useChannel } from "@/lib/realtime"

type Stream = {
  camera_id: string
  name: string
  role: string
  path: string
  whep_url: string
  status: string
}

export default function LiveRoomPage() {
  return (
    <React.Suspense>
      <LiveRoom />
    </React.Suspense>
  )
}

function LiveRoom() {
  const { sessionId, roomId } = useParams<{
    sessionId: string
    roomId: string
  }>()
  const search = useSearchParams()
  const { can } = useAuth()
  const now = useNow(1000)
  const session = useQuery({
    queryKey: ["session", sessionId],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/sessions/{session_id}", {
          params: { path: { session_id: sessionId } },
        })
      ),
  })
  const plan = useSeatPlan(sessionId)
  const incidents = useActiveIncidents(sessionId)
  const live = useQuery({
    queryKey: ["live-token", roomId],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/live/{room_id}/token", {
          params: { path: { room_id: roomId } },
        })
      ),
    enabled: can("live.view"),
    refetchInterval: (q) =>
      Math.max(30_000, ((q.state.data?.expires_in ?? 300) - 30) * 1000),
  })
  const [flash, setFlash] = React.useState<Set<string>>(new Set())
  const [selected, setSelected] = React.useState<SeatState | null>(null)

  useChannel(`room:${roomId}`, (m) => {
    const seat = (m.data.incident as { seat_id?: string } | undefined)?.seat_id
    if (m.data.type === "incident.created" && seat) {
      setFlash((s) => new Set(s).add(seat))
      setTimeout(
        () =>
          setFlash((s) => {
            const n = new Set(s)
            n.delete(seat)
            return n
          }),
        3500
      )
    }
  })

  const room = plan.data?.rooms.find((r) => r.room_id === roomId)
  const roomIncidents = React.useMemo(
    () => (incidents.data ?? []).filter((i) => i.room_id === roomId),
    [incidents.data, roomId]
  )
  const states = React.useMemo(
    () => (room ? seatStates(room.seats, roomIncidents) : []),
    [room, roomIncidents]
  )
  // Ghế được chỉ định qua ?seat= (mở từ Trung tâm chỉ huy) — suy ra, không đồng bộ state trong effect
  const [preselectDismissed, setPreselectDismissed] = React.useState(false)
  const preselect = search.get("seat")
  const current =
    selected ??
    (!preselectDismissed && preselect
      ? (states.find((s) => s.seat.seat_id === preselect) ?? null)
      : null)

  const streams = (live.data?.streams ?? []) as Stream[]
  const left = session.data
    ? (new Date(session.data.ends_at).getTime() - now) / 1000
    : 0

  return (
    <div className="grid min-h-0 flex-1 xl:grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)]">
      <section
        className="flex min-w-0 flex-col gap-3 border-r p-4"
        aria-label="Camera phòng thi"
      >
        <header className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
          <h2 className="text-lg font-semibold">
            {room?.code ?? "…"}{" "}
            <span className="text-base font-normal text-muted-foreground">
              {room?.name}
            </span>
          </h2>
          {session.data && (
            <span className="text-sm text-muted-foreground">
              {session.data.exam_name} ca {session.data.code}
            </span>
          )}
          {session.data && (
            <SessionClock seconds={left} className="ml-auto text-sm" />
          )}
        </header>
        {!can("live.view") ? (
          <Alert>
            <AlertDescription>
              Bạn không có quyền xem hình trực tiếp. Sơ đồ và vụ việc vẫn cập
              nhật theo thời gian thực.
            </AlertDescription>
          </Alert>
        ) : live.isLoading ? (
          <Skeleton className="aspect-video" />
        ) : live.error ? (
          <Alert variant="destructive">
            <AlertDescription>{errorMessage(live.error)}</AlertDescription>
          </Alert>
        ) : streams.length === 0 ? (
          <Alert>
            <AlertDescription>
              Phòng chưa gắn camera có luồng phát. Thêm thiết bị ở mục Thiết bị
              và Edge.
            </AlertDescription>
          </Alert>
        ) : (
          <div
            className={
              streams.length > 1 ? "grid gap-3 md:grid-cols-2" : "flex flex-col"
            }
          >
            {streams.map((s) => (
              <WhepPlayer
                key={s.camera_id}
                url={s.whep_url}
                token={live.data!.token}
                title={`${s.name} · ${s.role}`}
              />
            ))}
          </div>
        )}
        <p className="text-xs text-muted-foreground">
          Mọi lượt xem hình trực tiếp được ghi vào nhật ký kiểm toán. Video gốc
          không lưu trên máy chủ trung tâm.
        </p>
      </section>
      <section
        className="flex min-w-0 flex-col"
        aria-label="Sơ đồ và vụ việc của phòng"
      >
        <div className="bg-instrument border-b p-4">
          {plan.isLoading ? (
            <Skeleton className="h-72" />
          ) : room ? (
            <SeatMap
              states={states}
              flash={flash}
              selected={current?.seat.seat_id}
              onSelect={setSelected}
              label={`Sơ đồ phòng ${room.code}`}
            />
          ) : (
            <p className="text-sm text-muted-foreground">
              Phòng này không thuộc ca thi đã chọn.
            </p>
          )}
          <SeatLegend className="mt-3" />
        </div>
        <div className="flex items-center justify-between border-b px-3 py-2.5">
          <h3 className="text-sm font-semibold">Vụ việc đang mở của phòng</h3>
          <span className="text-sm text-muted-foreground tabular-nums">
            {roomIncidents.length}
          </span>
        </div>
        <IncidentFeed items={roomIncidents} className="flex-1" />
      </section>
      <SeatDetail
        state={current}
        sessionId={sessionId}
        roomId={roomId}
        onOpenChange={(o) => {
          if (!o) {
            setSelected(null)
            setPreselectDismissed(true)
          }
        }}
      />
    </div>
  )
}
