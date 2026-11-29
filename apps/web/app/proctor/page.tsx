"use client"

/**
 * Chế độ giám thị (PWA trên điện thoại): danh sách cảnh báo của phòng mình phụ trách, định vị ghế,
 * xử lý nhanh bằng nút lớn, chụp ảnh hiện trường. Âm báo + rung khi có cảnh báo mới (cần bấm bật
 * một lần vì trình duyệt chặn tự phát âm thanh).
 */
import {
  BellRingingIcon,
  BellSlashIcon,
  CameraIcon,
  CheckIcon,
  FootprintsIcon,
  SunIcon,
  WifiSlashIcon,
  XIcon,
} from "@phosphor-icons/react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { usePathname, useRouter } from "next/navigation"
import * as React from "react"
import { toast } from "sonner"

import { Wordmark } from "@/components/brand/wordmark"
import { LinkButton } from "@/components/link-button"
import { SeatMap, seatStates } from "@/components/monitor/seat-map"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import {
  Empty,
  EmptyDescription,
  EmptyHeader,
  EmptyTitle,
} from "@/components/ui/empty"
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet"
import { Spinner } from "@/components/ui/spinner"
import { Textarea } from "@/components/ui/textarea"
import { useNow } from "@/hooks/use-now"
import { api, errorMessage, postForm, unwrap } from "@/lib/api/client"
import { useAuth } from "@/lib/auth"
import { BEHAVIOR, SEVERITY, severityOf } from "@/lib/domain"
import { fmtRelative } from "@/lib/format"
import { useSeatPlan, type Incident } from "@/lib/queries"
import { useChannel, useRealtime } from "@/lib/realtime"
import {
  isNetworkError,
  loadQueue,
  type QueuedAction,
  saveQueue,
  useOnline,
  useWakeLock,
} from "@/lib/offline"
import { cn } from "@/lib/utils"

const BAR: Record<string, string> = {
  LOW: "bg-sev-low",
  MEDIUM: "bg-sev-medium",
  HIGH: "bg-sev-high",
  CRITICAL: "bg-sev-critical",
}

export default function ProctorPage() {
  const { status, can } = useAuth()
  const router = useRouter()
  const pathname = usePathname()
  React.useEffect(() => {
    if (status === "anonymous")
      router.replace(`/login?next=${encodeURIComponent(pathname)}`)
  }, [status, pathname, router])
  if (status !== "authenticated")
    return <div className="min-h-svh bg-background" />
  if (!can("alert.handle"))
    return <p className="p-6">Tài khoản này không có quyền xử lý cảnh báo.</p>
  return <Proctor />
}

function useAlarm() {
  const ctx = React.useRef<AudioContext | null>(null)
  const [on, setOn] = React.useState(false)
  const enable = () => {
    ctx.current ??= new AudioContext()
    void ctx.current.resume()
    setOn(true)
  }
  const ring = React.useCallback(
    (critical: boolean) => {
      if (on && ctx.current) {
        const c = ctx.current
        for (let i = 0; i < (critical ? 3 : 1); i++) {
          const o = c.createOscillator()
          const g = c.createGain()
          o.frequency.value = critical ? 880 : 660
          g.gain.setValueAtTime(0.0001, c.currentTime + i * 0.25)
          g.gain.exponentialRampToValueAtTime(
            0.25,
            c.currentTime + i * 0.25 + 0.02
          )
          g.gain.exponentialRampToValueAtTime(
            0.0001,
            c.currentTime + i * 0.25 + 0.18
          )
          o.connect(g).connect(c.destination)
          o.start(c.currentTime + i * 0.25)
          o.stop(c.currentTime + i * 0.25 + 0.2)
        }
      }
      navigator.vibrate?.(critical ? [200, 100, 200, 100, 200] : [200])
    },
    [on]
  )
  return { on, enable, disable: () => setOn(false), ring }
}

function Proctor() {
  const now = useNow(15_000)
  const { state } = useRealtime()
  const alarm = useAlarm()
  const q = useQuery({
    queryKey: ["queue"],
    queryFn: () => unwrap(api.GET("/api/v1/incidents/queue")),
    refetchInterval: 20_000,
  })
  const [open, setOpen] = React.useState<Incident | null>(null)
  const online = useOnline()
  const wake = useWakeLock()
  const qc = useQueryClient()
  const [pending, setPending] = React.useState<QueuedAction[]>(loadQueue)
  const flushing = React.useRef(false)

  React.useEffect(() => {
    // Chỉ bản build production: tránh cache mã cũ khi phát triển
    if (process.env.NODE_ENV === "production" && "serviceWorker" in navigator)
      void navigator.serviceWorker.register("/sw.js").catch(() => {})
  }, [])

  const enqueue = React.useCallback((a: QueuedAction) => {
    setPending((q) => {
      const next = [...q, a]
      saveQueue(next)
      return next
    })
    toast.warning("Mất mạng — đã lưu thao tác, sẽ tự gửi khi có mạng.")
  }, [])

  React.useEffect(() => {
    if (!online || !pending.length || flushing.current) return
    flushing.current = true
    void (async () => {
      let left = [...pending]
      let sent = 0
      while (left.length) {
        const a = left[0]
        try {
          await unwrap(
            api.POST("/api/v1/incidents/{incident_id}/actions", {
              params: { path: { incident_id: a.incidentId } },
              body: {
                action: a.action,
                notes: a.notes,
                witnessed: !!a.witnessed,
              },
            })
          )
          sent++
        } catch (e) {
          if (isNetworkError(e)) {
            // mạng chưa thông thật (máy báo có mạng): chờ 5 s rồi mới thử lại, giữ phần còn lại
            await new Promise((r) => setTimeout(r, 5000))
            break
          }
          toast.error(`Không gửi được thao tác đã lưu: ${errorMessage(e)}`)
        }
        left = left.slice(1)
      }
      saveQueue(left)
      setPending(left)
      flushing.current = false
      if (sent) {
        toast.success(`Đã gửi ${sent} thao tác đã lưu khi mất mạng.`)
        void qc.invalidateQueries({ queryKey: ["queue"] })
      }
    })()
  }, [online, pending, qc])

  useChannel("alerts", (m) => {
    if (m.data.type !== "incident.created") return
    const inc = m.data.incident as
      | { severity?: string; seat_label?: string | null; behaviors?: string[] }
      | undefined
    alarm.ring(inc?.severity === "CRITICAL")
    toast.warning(
      `Cảnh báo mới: ${(inc?.behaviors ?? []).map((b) => BEHAVIOR[b] ?? b).join(", ")} — ${inc?.seat_label ? `ghế ${inc.seat_label}` : "toàn phòng"}`
    )
  })

  const items = q.data ?? []
  return (
    <div className="flex min-h-svh flex-col bg-background">
      <header className="sticky top-0 z-10 flex items-center gap-3 border-b bg-background/95 px-4 py-3 backdrop-blur">
        <Wordmark compact />
        <h1 className="text-base font-semibold">Giám thị</h1>
        <span
          className={cn(
            "size-2",
            state === "live"
              ? "bg-ok"
              : state === "connecting"
                ? "animate-pulse bg-sev-medium"
                : "bg-sev-critical"
          )}
          role="img"
          aria-label={
            state === "live"
              ? "Đã kết nối"
              : state === "connecting"
                ? "Đang kết nối"
                : "Mất kết nối"
          }
        />
        {wake.supported && (
          <Button
            variant={wake.on ? "secondary" : "outline"}
            size="sm"
            className="ml-auto h-10"
            aria-pressed={wake.on}
            onClick={wake.toggle}
          >
            <SunIcon weight="bold" data-icon="inline-start" />
            {wake.on ? "Màn hình luôn sáng" : "Giữ màn hình sáng"}
          </Button>
        )}
        <Button
          variant={alarm.on ? "secondary" : "default"}
          size="sm"
          className={cn("h-10", !wake.supported && "ml-auto")}
          onClick={alarm.on ? alarm.disable : alarm.enable}
        >
          {alarm.on ? (
            <BellRingingIcon weight="bold" data-icon="inline-start" />
          ) : (
            <BellSlashIcon weight="bold" data-icon="inline-start" />
          )}
          {alarm.on ? "Âm báo bật" : "Bật âm báo"}
        </Button>
      </header>
      {(!online || pending.length > 0) && (
        <div
          role="status"
          className="flex items-center gap-2 border-b border-sev-medium/40 bg-sev-medium/10 px-4 py-2 text-sm text-sev-medium-text"
        >
          <WifiSlashIcon weight="bold" aria-hidden />
          {!online
            ? `Mất mạng — cảnh báo mới sẽ đến khi có kết nối lại.${pending.length ? ` ${pending.length} thao tác chờ gửi.` : ""}`
            : `Đang gửi ${pending.length} thao tác đã lưu…`}
        </div>
      )}
      <main className="flex flex-1 flex-col gap-3 p-3">
        <p className="px-1 text-sm text-muted-foreground">
          {items.length
            ? `${items.length} cảnh báo cần xử lý, ưu tiên cao ở trên.`
            : ""}
        </p>
        {q.isLoading && <Spinner className="mx-auto mt-10" />}
        {!q.isLoading && items.length === 0 && (
          <Empty className="mt-6 border">
            <EmptyHeader>
              <EmptyTitle>Không có cảnh báo</EmptyTitle>
              <EmptyDescription>
                Bật âm báo để được nhắc ngay khi có cảnh báo mới ở phòng bạn phụ
                trách.
              </EmptyDescription>
            </EmptyHeader>
          </Empty>
        )}
        {items.map((i) => {
          const sev = severityOf(i.severity)
          return (
            <button
              key={i.id}
              type="button"
              onClick={() => setOpen(i)}
              className="grid grid-cols-[4px_auto_1fr] items-stretch gap-3 rounded-sm border bg-card p-3 text-left active:scale-[0.99]"
            >
              <span className={cn("rounded-sm", BAR[sev])} aria-hidden />
              <span className="flex min-w-14 flex-col items-center justify-center">
                <span className="font-mono text-2xl font-semibold">
                  {i.seat_label ?? "—"}
                </span>
                <span className="text-xs text-muted-foreground">
                  {i.room_code}
                </span>
              </span>
              <span className="flex min-w-0 flex-col gap-1">
                <span className="text-base font-medium">
                  {i.behaviors.map((b) => BEHAVIOR[b] ?? b).join(", ")}
                </span>
                <span className="flex items-center gap-2 text-sm text-muted-foreground">
                  <Badge variant={sev.toLowerCase() as "low"}>
                    {SEVERITY[sev].label}
                  </Badge>
                  <span>{fmtRelative(i.opened_at, now)}</span>
                </span>
              </span>
            </button>
          )
        })}
      </main>
      <AlertSheet
        incident={open}
        onClose={() => setOpen(null)}
        onQueue={enqueue}
      />
    </div>
  )
}

function AlertSheet({
  incident,
  onClose,
  onQueue,
}: {
  incident: Incident | null
  onClose: () => void
  onQueue: (a: QueuedAction) => void
}) {
  const qc = useQueryClient()
  const plan = useSeatPlan(incident?.session_id)
  const [mode, setMode] = React.useState<"confirm" | "dismiss" | null>(null)
  const [notes, setNotes] = React.useState("")
  const [witnessed, setWitnessed] = React.useState(true)
  const fileRef = React.useRef<HTMLInputElement>(null)
  const act = useMutation({
    // Tự xử lý mất mạng (xếp hàng) ⇒ không để TanStack Query tạm dừng mutation khi offline
    networkMode: "always",
    mutationFn: async (body: {
      action: "acknowledge" | "confirm" | "dismiss"
      notes?: string
      witnessed?: boolean
    }) => {
      const queue = () => {
        onQueue({
          incidentId: incident!.id,
          ...body,
          at: new Date().toISOString(),
        })
        return null
      }
      if (!navigator.onLine) return queue()
      try {
        return await unwrap(
          api.POST("/api/v1/incidents/{incident_id}/actions", {
            params: { path: { incident_id: incident!.id } },
            body: { ...body, witnessed: !!body.witnessed },
          })
        )
      } catch (e) {
        if (isNetworkError(e)) return queue()
        throw e
      }
    },
    onSuccess: (r, v) => {
      if (r === null) {
        setMode(null)
        setNotes("")
        onClose()
        return
      }
      toast.success(
        v.action === "acknowledge"
          ? "Đã nhận — đến kiểm tra ghế."
          : r.status === "ESCALATED"
            ? "Đã ghi xác nhận; vụ nghiêm trọng chờ người thứ hai đồng ký."
            : "Đã cập nhật vụ việc."
      )
      void qc.invalidateQueries({ queryKey: ["queue"] })
      setMode(null)
      setNotes("")
      if (v.action !== "acknowledge") onClose()
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  const photo = useMutation({
    mutationFn: (file: File) => {
      const f = new FormData()
      f.append("image", file)
      return postForm(`/api/v1/incidents/${incident!.id}/photos`, f)
    },
    onSuccess: () => toast.success("Đã lưu ảnh hiện trường kèm mã băm."),
    onError: (e) => toast.error(errorMessage(e)),
  })
  const room = plan.data?.rooms.find((r) => r.room_id === incident?.room_id)
  return (
    <Sheet open={!!incident} onOpenChange={(o) => !o && onClose()}>
      <SheetContent side="bottom" className="max-h-[92svh] overflow-auto">
        {incident && (
          <>
            <SheetHeader>
              <SheetTitle className="text-lg">
                {incident.behaviors.map((b) => BEHAVIOR[b] ?? b).join(", ")}
              </SheetTitle>
              <SheetDescription>
                Phòng {incident.room_code},{" "}
                {incident.seat_label
                  ? `ghế ${incident.seat_label}`
                  : "toàn phòng"}
                {incident.candidate_name ? ` — ${incident.candidate_name}` : ""}
              </SheetDescription>
            </SheetHeader>
            <div className="flex flex-col gap-4 px-4 pb-6">
              {room && (
                <div className="bg-instrument rounded-sm border p-2">
                  <SeatMap
                    states={seatStates(room.seats, [])}
                    selected={incident.seat_id}
                    compact={false}
                    label={`Vị trí ghế ${incident.seat_label} trong phòng ${room.code}`}
                  />
                </div>
              )}
              {mode ? (
                <div className="flex flex-col gap-3">
                  <Textarea
                    value={notes}
                    onChange={(e) => setNotes(e.target.value)}
                    rows={3}
                    placeholder={
                      mode === "confirm"
                        ? "Mô tả ngắn điều bạn thấy (bắt buộc)"
                        : "Lý do bỏ qua (bắt buộc)"
                    }
                    aria-label="Ghi chú"
                    autoFocus
                  />
                  {mode === "confirm" && (
                    <label className="flex items-center gap-2 text-base">
                      <Checkbox
                        checked={witnessed}
                        onCheckedChange={(v) => setWitnessed(!!v)}
                      />
                      Tôi đã trực tiếp chứng kiến
                    </label>
                  )}
                  <div className="grid grid-cols-2 gap-2">
                    <Button
                      variant="ghost"
                      className="h-12"
                      onClick={() => setMode(null)}
                    >
                      Quay lại
                    </Button>
                    <Button
                      className="h-12"
                      disabled={notes.trim().length < 5 || act.isPending}
                      onClick={() =>
                        act.mutate({
                          action: mode,
                          notes: notes.trim(),
                          witnessed: mode === "confirm" ? witnessed : undefined,
                        })
                      }
                    >
                      {mode === "confirm"
                        ? "Xác nhận vi phạm"
                        : "Bỏ qua cảnh báo"}
                    </Button>
                  </div>
                </div>
              ) : (
                <div className="grid grid-cols-2 gap-2">
                  {incident.status === "OPEN" && (
                    <Button
                      className="col-span-2 h-14 text-base"
                      disabled={act.isPending}
                      onClick={() => act.mutate({ action: "acknowledge" })}
                    >
                      <FootprintsIcon weight="bold" data-icon="inline-start" />
                      Tôi đang đến kiểm tra
                    </Button>
                  )}
                  <Button
                    variant="secondary"
                    className="h-14 text-base"
                    onClick={() => setMode("confirm")}
                  >
                    <CheckIcon weight="bold" data-icon="inline-start" />
                    Xác nhận
                  </Button>
                  <Button
                    variant="outline"
                    className="h-14 text-base"
                    onClick={() => setMode("dismiss")}
                  >
                    <XIcon weight="bold" data-icon="inline-start" />
                    Bỏ qua
                  </Button>
                  <input
                    ref={fileRef}
                    type="file"
                    accept="image/*"
                    capture="environment"
                    className="sr-only"
                    tabIndex={-1}
                    aria-label="Chụp ảnh hiện trường"
                    onChange={(e) => {
                      const f = e.target.files?.[0]
                      if (f) photo.mutate(f)
                      e.target.value = ""
                    }}
                  />
                  <Button
                    variant="outline"
                    className="h-14 text-base"
                    disabled={photo.isPending}
                    onClick={() => fileRef.current?.click()}
                  >
                    <CameraIcon weight="bold" data-icon="inline-start" />
                    Chụp hiện trường
                  </Button>
                  <LinkButton
                    variant="ghost"
                    className="h-14 text-base"
                    href={`/incidents/${incident.id}`}
                  >
                    Chi tiết đầy đủ
                  </LinkButton>
                </div>
              )}
            </div>
          </>
        )}
      </SheetContent>
    </Sheet>
  )
}
