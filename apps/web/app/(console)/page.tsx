"use client"

import { ArrowUpRightIcon, CalendarPlusIcon } from "@phosphor-icons/react"
import Link from "next/link"
import * as React from "react"

import { LinkButton } from "@/components/link-button"
import { IncidentFeed } from "@/components/monitor/incident-feed"
import { SessionClock } from "@/components/monitor/session-clock"
import { SeatDetail } from "@/components/monitor/seat-detail"
import {
  SeatLegend,
  SeatMap,
  seatStates,
  type SeatState,
} from "@/components/monitor/seat-map"
import {
  Empty,
  EmptyContent,
  EmptyDescription,
  EmptyHeader,
  EmptyTitle,
} from "@/components/ui/empty"
import { Skeleton } from "@/components/ui/skeleton"
import { useNow } from "@/hooks/use-now"
import { useAuth } from "@/lib/auth"
import { SEVERITY, severityOf, type Severity } from "@/lib/domain"
import {
  useActiveIncidents,
  useEdgeNodes,
  useLiveSessions,
  useSeatPlan,
  type Incident,
  type Session,
} from "@/lib/queries"
import { useChannel } from "@/lib/realtime"
import { cn } from "@/lib/utils"

export default function CommandCenterPage() {
  const sessions = useLiveSessions()
  const incidents = useActiveIncidents()
  const [fresh, setFresh] = React.useState<Set<string>>(new Set())
  const [flashSeats, setFlashSeats] = React.useState<Set<string>>(new Set())

  useChannel("alerts", (m) => {
    if (m.data.type !== "incident.created") return
    const inc = m.data.incident as
      { id: string; seat_id: string | null } | undefined
    if (!inc) return
    setFresh((s) => new Set(s).add(inc.id))
    if (inc.seat_id) {
      const seatId = inc.seat_id
      setFlashSeats((s) => new Set(s).add(seatId))
      setTimeout(
        () =>
          setFlashSeats((s) => {
            const n = new Set(s)
            n.delete(seatId)
            return n
          }),
        3500
      )
    }
  })

  const live = sessions.data ?? []
  const feed = React.useMemo(
    () =>
      [...(incidents.data ?? [])].sort(
        (a, b) => +new Date(b.last_event_at) - +new Date(a.last_event_at)
      ),
    [incidents.data]
  )

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <StatusStrip
        sessions={live}
        incidents={incidents.data ?? []}
        loading={sessions.isLoading}
      />
      <div className="grid min-h-0 flex-1 xl:grid-cols-[minmax(0,1fr)_380px]">
        <section
          aria-label="Các phòng đang thi"
          className="min-w-0 border-r p-4"
        >
          {sessions.isLoading ? (
            <div className="grid gap-4 md:grid-cols-2">
              <Skeleton className="h-72" />
              <Skeleton className="h-72" />
            </div>
          ) : live.length === 0 ? (
            <NoLiveSessions />
          ) : (
            <div className="flex flex-col gap-6">
              {live.map((s) => (
                <SessionRooms
                  key={s.id}
                  session={s}
                  incidents={(incidents.data ?? []).filter(
                    (i) => i.session_id === s.id
                  )}
                  flash={flashSeats}
                />
              ))}
              <SeatLegend />
            </div>
          )}
        </section>
        <aside
          aria-label="Vụ việc đang mở"
          className="flex min-h-[420px] flex-col xl:max-h-[calc(100svh-3rem-3.25rem)]"
        >
          <div className="flex items-center justify-between border-b px-3 py-2.5">
            <h2 className="text-sm font-semibold">Vụ việc đang mở</h2>
            <LinkButton variant="link" size="sm" href="/triage">
              Mở hàng đợi xử lý
            </LinkButton>
          </div>
          <IncidentFeed items={feed} fresh={fresh} className="flex-1" />
        </aside>
      </div>
    </div>
  )
}

function StatusStrip({
  sessions,
  incidents,
  loading,
}: {
  sessions: Session[]
  incidents: Incident[]
  loading: boolean
}) {
  const edges = useEdgeNodes()
  const now = useNow(10_000)
  const counts = incidents.reduce<Record<Severity, number>>(
    (acc, i) => {
      acc[severityOf(i.severity)] += 1
      return acc
    },
    { LOW: 0, MEDIUM: 0, HIGH: 0, CRITICAL: 0 }
  )
  const candidates = sessions.reduce((n, s) => n + s.candidate_count, 0)
  const online = (edges.data ?? []).filter(
    (e) =>
      e.last_heartbeat_at &&
      now - new Date(String(e.last_heartbeat_at)).getTime() < 60_000
  ).length
  const cells: { label: string; value: React.ReactNode; hint?: string }[] = [
    { label: "Ca đang diễn ra", value: loading ? "…" : sessions.length },
    { label: "Thí sinh trong các ca", value: loading ? "…" : candidates },
    {
      label: "Vụ việc theo mức độ",
      value: (
        <span className="flex items-center gap-3">
          {(["CRITICAL", "HIGH", "MEDIUM", "LOW"] as Severity[]).map((s) => (
            <span
              key={s}
              className="flex items-center gap-1.5"
              title={SEVERITY[s].label}
            >
              <span className={cn("size-2", SEVERITY[s].dot)} aria-hidden />
              <span className="sr-only">{SEVERITY[s].label}</span>
              {counts[s]}
            </span>
          ))}
        </span>
      ),
    },
  ]
  if (edges.data)
    cells.push({
      label: "Edge trực tuyến",
      value: `${online}/${edges.data.length}`,
      hint: "Heartbeat trong 60 giây gần nhất",
    })
  return (
    <dl className="grid grid-cols-2 border-b md:grid-cols-4">
      {cells.map((c) => (
        <div
          key={c.label}
          className="flex flex-col gap-1 border-r px-4 py-3 last:border-r-0"
          title={c.hint}
        >
          <dt className="text-xs text-muted-foreground">{c.label}</dt>
          <dd className="text-xl font-semibold tabular-nums">{c.value}</dd>
        </div>
      ))}
    </dl>
  )
}

function SessionRooms({
  session,
  incidents,
  flash,
}: {
  session: Session
  incidents: Incident[]
  flash: Set<string>
}) {
  const plan = useSeatPlan(session.id)
  const now = useNow(1000)
  const [selected, setSelected] = React.useState<{
    room: string
    state: SeatState
  } | null>(null)
  const left = (new Date(session.ends_at).getTime() - now) / 1000

  return (
    <section
      aria-labelledby={`s-${session.id}`}
      className="flex flex-col gap-3"
    >
      <header className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
        <h2 id={`s-${session.id}`} className="text-base font-semibold">
          {session.exam_name}{" "}
          <span className="text-muted-foreground">ca {session.code}</span>
        </h2>
        <SessionClock seconds={left} className="text-sm" />
        {session.status !== "IN_PROGRESS" && (
          <span className="text-sm text-sev-medium">
            {session.status === "PAUSED" ? "Đang tạm dừng" : "Đang điểm danh"}
          </span>
        )}
        <LinkButton
          variant="link"
          size="sm"
          className="ml-auto"
          href={`/sessions/${session.id}`}
        >
          Chi tiết ca thi
        </LinkButton>
      </header>
      {plan.isLoading ? (
        <Skeleton className="h-64" />
      ) : (
        <div className="grid gap-4 md:grid-cols-2 2xl:grid-cols-3">
          {(plan.data?.rooms ?? []).map((room) => {
            const roomInc = incidents.filter((i) => i.room_id === room.room_id)
            const states = seatStates(room.seats, roomInc)
            const roomLevel = roomInc.filter((i) => !i.seat_id)
            const present = room.seats.filter(
              (s) => s.status === "CHECKED_IN"
            ).length
            return (
              <article
                key={room.room_id}
                className="flex flex-col border bg-card"
              >
                <header className="flex items-center gap-3 border-b px-3 py-2">
                  <h3 className="text-sm font-semibold">{room.code}</h3>
                  <span className="truncate text-xs text-muted-foreground">
                    {room.name}
                  </span>
                  <span
                    className="ml-auto text-xs text-muted-foreground tabular-nums"
                    title="Đã điểm danh / được xếp"
                  >
                    {present}/{room.seats.length}
                  </span>
                  <LinkButton
                    variant="ghost"
                    size="icon-xs"
                    aria-label={`Mở phòng ${room.code}`}
                    href={`/live/${session.id}/${room.room_id}`}
                  >
                    <ArrowUpRightIcon />
                  </LinkButton>
                </header>
                {roomLevel.length > 0 && (
                  <Link
                    href={`/incidents/${roomLevel[0].id}`}
                    className="flex items-center gap-2 border-b bg-sev-critical/10 px-3 py-1.5 text-xs text-sev-critical-text hover:bg-sev-critical/15"
                  >
                    Cảnh báo toàn phòng:{" "}
                    {roomLevel.map((i) => i.behaviors_vi.join(", ")).join("; ")}
                  </Link>
                )}
                <div className="bg-instrument p-3">
                  <SeatMap
                    states={states}
                    flash={flash}
                    selected={
                      selected?.room === room.room_id
                        ? selected.state.seat.seat_id
                        : null
                    }
                    onSelect={(st) =>
                      setSelected({ room: room.room_id, state: st })
                    }
                    label={`Sơ đồ phòng ${room.code}`}
                  />
                </div>
              </article>
            )
          })}
        </div>
      )}
      <SeatDetail
        state={selected?.state ?? null}
        sessionId={session.id}
        roomId={selected?.room ?? null}
        onOpenChange={(open) => !open && setSelected(null)}
      />
    </section>
  )
}

function NoLiveSessions() {
  const { can } = useAuth()
  return (
    <Empty className="border">
      <EmptyHeader>
        <EmptyTitle>Chưa có ca thi nào đang diễn ra</EmptyTitle>
        <EmptyDescription>
          Sơ đồ các phòng sẽ hiện ở đây khi ca thi được bắt đầu. Vụ việc vẫn
          được ghi nhận nếu Edge gửi về trễ.
        </EmptyDescription>
      </EmptyHeader>
      {can("exam.plan") && (
        <EmptyContent>
          <LinkButton href="/exams">
            <CalendarPlusIcon data-icon="inline-start" />
            Lên lịch ca thi
          </LinkButton>
        </EmptyContent>
      )}
    </Empty>
  )
}
