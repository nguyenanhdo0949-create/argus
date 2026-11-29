"use client"

import {
  ArrowFatLinesUpIcon,
  CameraPlusIcon,
  CheckCircleIcon,
  FilePdfIcon,
  GavelIcon,
  HandPalmIcon,
  XCircleIcon,
} from "@phosphor-icons/react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import Link from "next/link"
import * as React from "react"
import { toast } from "sonner"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import {
  Field,
  FieldDescription,
  FieldGroup,
  FieldLabel,
} from "@/components/ui/field"
import { Kbd } from "@/components/ui/kbd"
import { Progress } from "@/components/ui/progress"
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Separator } from "@/components/ui/separator"
import { Skeleton } from "@/components/ui/skeleton"
import { Spinner } from "@/components/ui/spinner"
import { Textarea } from "@/components/ui/textarea"
import {
  api,
  downloadFile,
  errorMessage,
  postForm,
  unwrap,
  type Schemas,
} from "@/lib/api/client"
import { useAuth } from "@/lib/auth"
import { FAMILY, INCIDENT_STATUS, SEVERITY, severityOf } from "@/lib/domain"
import { fmtDateTime, fmtPct, fmtTime } from "@/lib/format"
import { cn } from "@/lib/utils"

import { SignalLanes } from "./signal-lanes"
import { EvidenceViewer } from "./evidence-viewer"
import { Explanation } from "./explanation"

type Detail = Schemas["IncidentDetail"]
type FloorAction = "acknowledge" | "escalate" | "confirm" | "dismiss"

const FLOOR: Record<
  FloorAction,
  {
    label: string
    key: string
    from: string[]
    icon: typeof CheckCircleIcon
    needsNotes: boolean
  }
> = {
  acknowledge: {
    label: "Tiếp nhận",
    key: "a",
    from: ["OPEN"],
    icon: HandPalmIcon,
    needsNotes: false,
  },
  escalate: {
    label: "Chuyển cấp",
    key: "e",
    from: ["OPEN", "ACKNOWLEDGED"],
    icon: ArrowFatLinesUpIcon,
    needsNotes: false,
  },
  confirm: {
    label: "Xác nhận vi phạm",
    key: "c",
    from: ["OPEN", "ACKNOWLEDGED", "ESCALATED"],
    icon: CheckCircleIcon,
    needsNotes: true,
  },
  dismiss: {
    label: "Bỏ qua",
    key: "d",
    from: ["OPEN", "ACKNOWLEDGED", "ESCALATED"],
    icon: XCircleIcon,
    needsNotes: true,
  },
}

const REASONS: Record<
  "confirm" | "dismiss",
  { value: string; label: string }[]
> = {
  confirm: [
    { value: "evidence_clear", label: "Bằng chứng rõ ràng" },
    { value: "witnessed", label: "Giám thị chứng kiến" },
    { value: "candidate_admitted", label: "Thí sinh thừa nhận" },
  ],
  dismiss: [
    { value: "false_positive", label: "Hệ thống nhận nhầm" },
    { value: "allowed_behavior", label: "Hành vi được phép" },
    { value: "staff_present", label: "Là giám thị/cán bộ" },
    { value: "duplicate", label: "Trùng vụ việc khác" },
  ],
}

export function useIncident(id: string | null) {
  return useQuery({
    queryKey: ["incidents", "detail", id],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/incidents/{incident_id}", {
          params: { path: { incident_id: id! } },
        })
      ),
    enabled: !!id,
  })
}

export function IncidentWorkspace({
  id,
  onActed,
  shortcuts = true,
}: {
  id: string
  onActed?: (inc: Schemas["IncidentOut"]) => void
  shortcuts?: boolean
}) {
  const q = useIncident(id)
  const { can } = useAuth()
  const qc = useQueryClient()
  const [dialog, setDialog] = React.useState<
    FloorAction | "decide" | "appeal" | "appeal-decide" | null
  >(null)

  const act = useMutation({
    mutationFn: (body: {
      action: FloorAction
      notes?: string
      reason_code?: string
      witnessed?: boolean
    }) =>
      unwrap(
        api.POST("/api/v1/incidents/{incident_id}/actions", {
          params: { path: { incident_id: id } },
          body: { ...body, witnessed: !!body.witnessed },
        })
      ),
    onSuccess: (inc, vars) => {
      const pendingCosign =
        vars.action === "confirm" && inc.status === "ESCALATED"
      toast.success(
        pendingCosign
          ? "Đã ghi xác nhận thứ nhất — vụ việc nghiêm trọng cần người thứ hai có quyền đồng ký."
          : `${FLOOR[vars.action].label}: đã cập nhật vụ việc.`
      )
      setDialog(null)
      void qc.invalidateQueries({ queryKey: ["incidents"] })
      void qc.invalidateQueries({ queryKey: ["queue"] })
      onActed?.(inc)
    },
    onError: (e) => toast.error(errorMessage(e)),
  })

  const status = q.data?.status
  React.useEffect(() => {
    if (!shortcuts || !status || !can("alert.handle")) return
    const onKey = (e: KeyboardEvent) => {
      if (dialog || e.ctrlKey || e.metaKey || e.altKey || e.repeat) return
      const t = e.target as HTMLElement | null
      if (
        t &&
        (t.isContentEditable ||
          ["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName))
      )
        return
      const entry = (
        Object.entries(FLOOR) as [FloorAction, (typeof FLOOR)[FloorAction]][]
      ).find(([, v]) => v.key === e.key.toLowerCase())
      if (!entry || !entry[1].from.includes(status)) return
      e.preventDefault()
      if (entry[1].needsNotes) setDialog(entry[0])
      else act.mutate({ action: entry[0] })
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [shortcuts, status, dialog, can, act])

  if (q.isLoading) return <WorkspaceSkeleton />
  if (q.error || !q.data)
    return (
      <p className="p-6 text-sm text-destructive">{errorMessage(q.error)}</p>
    )
  const inc = q.data
  const sev = severityOf(inc.severity)
  const contributions = ((inc.explanation as { contributions?: unknown[] })
    ?.contributions ?? []) as Parameters<typeof Explanation>[0]["contributions"]

  return (
    <article
      className="flex flex-col gap-5 p-4 lg:p-6"
      aria-labelledby={`inc-${inc.id}`}
    >
      <header className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant={sev.toLowerCase() as "low"}>
            {SEVERITY[sev].label}
          </Badge>
          <Badge variant="outline">{FAMILY[inc.family] ?? inc.family}</Badge>
          <Badge
            variant={INCIDENT_STATUS[inc.status]?.active ? "info" : "secondary"}
          >
            {INCIDENT_STATUS[inc.status]?.label ?? inc.status}
          </Badge>
          <span className="ml-auto font-mono text-xs text-muted-foreground">
            #{inc.id.slice(0, 8)}
          </span>
        </div>
        <h2 id={`inc-${inc.id}`} className="text-xl font-semibold">
          {inc.behaviors_vi.join(", ")}
        </h2>
        <dl className="grid grid-cols-2 gap-x-6 gap-y-2 text-sm sm:grid-cols-4">
          <Meta label="Phòng">{inc.room_code}</Meta>
          <Meta label="Ghế">{inc.seat_label ?? "Toàn phòng"}</Meta>
          <Meta label="Thí sinh">
            {inc.candidate_name ? (
              <span>
                {inc.candidate_name}{" "}
                <span className="font-mono text-muted-foreground">
                  {inc.candidate_code}
                </span>
              </span>
            ) : (
              "—"
            )}
          </Meta>
          <Meta label="Ca thi">
            <Link
              className="underline-offset-4 hover:underline"
              href={`/sessions/${inc.session_id}`}
            >
              {inc.exam_name} {inc.session_code}
            </Link>
          </Meta>
          <Meta label="Mở lúc">{fmtDateTime(inc.opened_at)}</Meta>
          <Meta label="Sự kiện gần nhất">{fmtTime(inc.last_event_at)}</Meta>
          <Meta label="Số sự kiện">{inc.event_count}</Meta>
          <Meta label="Xác suất hợp nhất">
            <span className="flex items-center gap-2">
              <Progress
                value={inc.p_cheat * 100}
                className="h-1.5 w-20"
                aria-label="Xác suất gian lận hợp nhất"
              />
              <span className="tabular-nums">{fmtPct(inc.p_cheat)}</span>
            </span>
          </Meta>
        </dl>
      </header>

      <ActionBar
        inc={inc}
        pending={act.isPending}
        onAction={(a) =>
          FLOOR[a].needsNotes ? setDialog(a) : act.mutate({ action: a })
        }
        onOpen={setDialog}
      />

      <div className="grid gap-6 xl:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
        <div className="flex min-w-0 flex-col gap-6">
          <section className="flex flex-col gap-3" aria-labelledby="ev-h">
            <h3 id="ev-h" className="text-sm font-semibold">
              Bằng chứng
            </h3>
            <EvidenceViewer items={inc.evidence} incidentId={inc.id} />
          </section>
          <section className="flex flex-col gap-3" aria-labelledby="why-h">
            <h3 id="why-h" className="text-sm font-semibold">
              Vì sao hệ thống cảnh báo
            </h3>
            <Explanation contributions={contributions} />
          </section>
          {inc.candidate_id && (
            <section className="flex flex-col gap-3" aria-labelledby="sig-h">
              <h3 id="sig-h" className="text-sm font-semibold">
                Tín hiệu theo phút của thí sinh
              </h3>
              <SignalLanes incidentId={inc.id} openedAt={inc.opened_at} />
            </section>
          )}
        </div>
        <div className="flex min-w-0 flex-col gap-6">
          <History inc={inc} />
          {can("alert.handle") && <PhotoUpload incidentId={inc.id} />}
        </div>
      </div>

      <NotesDialog
        action={dialog === "confirm" || dialog === "dismiss" ? dialog : null}
        busy={act.isPending}
        severity={sev}
        onClose={() => setDialog(null)}
        onSubmit={(b) => act.mutate(b)}
      />
      <DecisionDialog
        open={dialog === "decide"}
        incidentId={inc.id}
        onClose={() => setDialog(null)}
      />
      <AppealDialog
        open={dialog === "appeal"}
        incidentId={inc.id}
        onClose={() => setDialog(null)}
      />
      <AppealDecisionDialog
        open={dialog === "appeal-decide"}
        incidentId={inc.id}
        appealId={
          (inc.appeals as { id: string; status: string }[]).find(
            (a) => a.status === "PENDING"
          )?.id ?? null
        }
        onClose={() => setDialog(null)}
      />
    </article>
  )
}

function Meta({
  label,
  children,
}: {
  label: string
  children: React.ReactNode
}) {
  return (
    <div className="flex min-w-0 flex-col gap-0.5">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="truncate">{children}</dd>
    </div>
  )
}

function ActionBar({
  inc,
  pending,
  onAction,
  onOpen,
}: {
  inc: Detail
  pending: boolean
  onAction: (a: FloorAction) => void
  onOpen: (d: "decide" | "appeal" | "appeal-decide") => void
}) {
  const { can } = useAuth()
  const [busyPdf, setBusyPdf] = React.useState(false)
  const floor = can("alert.handle")
    ? (
        Object.entries(FLOOR) as [FloorAction, (typeof FLOOR)[FloorAction]][]
      ).filter(([, v]) => v.from.includes(inc.status))
    : []
  return (
    <div
      className="flex flex-wrap items-center gap-2 border-y py-3"
      role="toolbar"
      aria-label="Xử lý vụ việc"
    >
      {floor.map(([a, v]) => (
        <Button
          key={a}
          variant={
            a === "confirm"
              ? "default"
              : a === "dismiss"
                ? "outline"
                : "secondary"
          }
          disabled={pending}
          onClick={() => onAction(a)}
        >
          <v.icon data-icon="inline-start" />
          {v.label}
          <Kbd className="ml-1 hidden md:inline-flex">
            {v.key.toUpperCase()}
          </Kbd>
        </Button>
      ))}
      {inc.status === "CONFIRMED" && can("incident.decide") && (
        <Button onClick={() => onOpen("decide")}>
          <GavelIcon data-icon="inline-start" />
          Ra quyết định xử lý
        </Button>
      )}
      {inc.status === "DECIDED" &&
        (can("incident.decide") || can("appeal.decide")) && (
          <Button variant="outline" onClick={() => onOpen("appeal")}>
            Ghi nhận khiếu nại
          </Button>
        )}
      {inc.status === "APPEALED" && can("appeal.decide") && (
        <Button onClick={() => onOpen("appeal-decide")}>
          <GavelIcon data-icon="inline-start" />
          Giải quyết khiếu nại
        </Button>
      )}
      {floor.length === 0 &&
        !["CONFIRMED", "DECIDED", "APPEALED"].includes(inc.status) && (
          <p className="text-sm text-muted-foreground">
            Vụ việc đã khép lại ở tầng xử lý tại phòng.
          </p>
        )}
      <Button
        variant="ghost"
        className="ml-auto"
        disabled={busyPdf}
        onClick={async () => {
          setBusyPdf(true)
          try {
            await downloadFile(
              `/api/v1/incidents/${inc.id}/minutes.pdf`,
              `bien-ban-${inc.id.slice(0, 8)}.pdf`
            )
          } catch (e) {
            toast.error(errorMessage(e))
          } finally {
            setBusyPdf(false)
          }
        }}
      >
        {busyPdf ? (
          <Spinner data-icon="inline-start" />
        ) : (
          <FilePdfIcon data-icon="inline-start" />
        )}
        Tải biên bản
      </Button>
    </div>
  )
}

const DECISION: Record<string, string> = {
  ACKNOWLEDGE: "Tiếp nhận",
  CONFIRM: "Xác nhận",
  DISMISS: "Bỏ qua",
  ESCALATE: "Chuyển cấp",
  DECIDE: "Quyết định",
  UPHOLD: "Giữ nguyên",
  OVERTURN: "Hủy bỏ",
}
const STAGE: Record<string, string> = {
  FLOOR: "Tại phòng",
  CO_SIGN: "Đồng ký",
  BOARD: "Hội đồng",
  APPEAL: "Khiếu nại",
}

function History({ inc }: { inc: Detail }) {
  const appeals = inc.appeals as {
    id: string
    status: string
    text: string
    submitted_at: string
    decision_notes: string | null
  }[]
  return (
    <section className="flex flex-col gap-3" aria-labelledby="hist-h">
      <h3 id="hist-h" className="text-sm font-semibold">
        Lịch sử xử lý
      </h3>
      {inc.reviews.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          Chưa có ai xử lý vụ việc này.
        </p>
      ) : (
        <ol className="flex flex-col gap-3">
          {inc.reviews.map((r) => (
            <li
              key={r.id}
              className="flex flex-col gap-0.5 border-l-2 border-primary/50 pl-3 text-sm"
            >
              <span className="flex flex-wrap gap-x-2">
                <span className="font-medium">
                  {DECISION[r.decision] ?? r.decision}
                </span>
                <span className="text-muted-foreground">
                  {STAGE[r.stage] ?? r.stage}
                </span>
                <span className="ml-auto font-mono text-xs text-muted-foreground tabular-nums">
                  {fmtDateTime(r.created_at)}
                </span>
              </span>
              <span className="text-muted-foreground">
                {r.reviewer_name ?? "—"}
              </span>
              {r.notes && <span>{r.notes}</span>}
            </li>
          ))}
        </ol>
      )}
      {inc.sanction && (
        <p className="border p-3 text-sm">
          <span className="text-muted-foreground">Hình thức xử lý: </span>
          {inc.sanction}
        </p>
      )}
      {appeals.length > 0 && (
        <>
          <Separator />
          <h4 className="text-sm font-semibold">Khiếu nại</h4>
          {appeals.map((a) => (
            <div key={a.id} className="flex flex-col gap-1 text-sm">
              <span className="text-xs text-muted-foreground">
                {fmtDateTime(a.submitted_at)} —{" "}
                {a.status === "PENDING" ? "Đang chờ giải quyết" : a.status}
              </span>
              <p>{a.text}</p>
              {a.decision_notes && (
                <p className="text-muted-foreground">
                  Kết luận: {a.decision_notes}
                </p>
              )}
            </div>
          ))}
        </>
      )}
    </section>
  )
}

function PhotoUpload({ incidentId }: { incidentId: string }) {
  const qc = useQueryClient()
  const ref = React.useRef<HTMLInputElement>(null)
  const up = useMutation({
    mutationFn: (file: File) => {
      const f = new FormData()
      f.append("image", file)
      return postForm(`/api/v1/incidents/${incidentId}/photos`, f)
    },
    onSuccess: () => {
      toast.success("Đã lưu ảnh hiện trường kèm mã băm SHA-256.")
      void qc.invalidateQueries({
        queryKey: ["incidents", "detail", incidentId],
      })
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  return (
    <section className="flex flex-col gap-2" aria-labelledby="photo-h">
      <h3 id="photo-h" className="text-sm font-semibold">
        Ảnh hiện trường
      </h3>
      <p className="text-sm text-muted-foreground">
        Giám thị chụp thêm ảnh tại chỗ (vd tài liệu thu giữ). Ảnh được băm và
        lưu như bằng chứng.
      </p>
      <input
        ref={ref}
        type="file"
        accept="image/jpeg,image/png,image/webp"
        capture="environment"
        className="sr-only"
        tabIndex={-1}
        aria-label="Chọn ảnh hiện trường"
        onChange={(e) => {
          const file = e.target.files?.[0]
          if (file) up.mutate(file)
          e.target.value = ""
        }}
      />
      <Button
        variant="outline"
        className="self-start"
        disabled={up.isPending}
        onClick={() => ref.current?.click()}
      >
        {up.isPending ? (
          <Spinner data-icon="inline-start" />
        ) : (
          <CameraPlusIcon data-icon="inline-start" />
        )}
        Thêm ảnh hiện trường
      </Button>
    </section>
  )
}

function NotesDialog({
  action,
  busy,
  severity,
  onClose,
  onSubmit,
}: {
  action: "confirm" | "dismiss" | null
  busy: boolean
  severity: string
  onClose: () => void
  onSubmit: (b: {
    action: FloorAction
    notes: string
    reason_code?: string
    witnessed?: boolean
  }) => void
}) {
  const [notes, setNotes] = React.useState("")
  const [reason, setReason] = React.useState<string>("")
  const [witnessed, setWitnessed] = React.useState(false)
  const valid = notes.trim().length >= 5
  return (
    <Dialog
      open={!!action}
      onOpenChange={(o) => {
        if (!o) {
          onClose()
          setNotes("")
          setReason("")
          setWitnessed(false)
        }
      }}
    >
      <DialogContent>
        <DialogHeader>
          <DialogTitle>
            {action === "confirm" ? "Xác nhận vi phạm" : "Bỏ qua cảnh báo"}
          </DialogTitle>
          <DialogDescription>
            {action === "confirm"
              ? severity === "CRITICAL"
                ? "Vụ việc nghiêm trọng cần hai người xác nhận độc lập (nguyên tắc bốn mắt)."
                : "Ghi rõ căn cứ. Thao tác được ghi vào nhật ký kiểm toán không thể sửa."
              : "Ghi rõ lý do bỏ qua để phục vụ hiệu chỉnh hệ thống và kiểm tra sau này."}
          </DialogDescription>
        </DialogHeader>
        <form
          id="notes-form"
          onSubmit={(e) => {
            e.preventDefault()
            if (action && valid)
              onSubmit({
                action,
                notes: notes.trim(),
                reason_code: reason || undefined,
                witnessed: action === "confirm" ? witnessed : undefined,
              })
          }}
        >
          <FieldGroup>
            {action && (
              <Field>
                <FieldLabel>Lý do</FieldLabel>
                <Select
                  items={
                    action
                      ? Object.fromEntries(
                          REASONS[action].map((r) => [r.value, r.label])
                        )
                      : {}
                  }
                  value={reason}
                  onValueChange={(v) => setReason(String(v ?? ""))}
                >
                  <SelectTrigger>
                    <SelectValue placeholder="Chọn lý do (không bắt buộc)" />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectGroup>
                      {REASONS[action].map((r) => (
                        <SelectItem key={r.value} value={r.value}>
                          {r.label}
                        </SelectItem>
                      ))}
                    </SelectGroup>
                  </SelectContent>
                </Select>
              </Field>
            )}
            <Field data-invalid={notes.length > 0 && !valid ? true : undefined}>
              <FieldLabel htmlFor="notes">Ghi chú</FieldLabel>
              <Textarea
                id="notes"
                value={notes}
                onChange={(e) => setNotes(e.target.value)}
                rows={4}
                aria-invalid={notes.length > 0 && !valid}
                autoFocus
              />
              <FieldDescription>Tối thiểu 5 ký tự.</FieldDescription>
            </Field>
            {action === "confirm" && (
              <Field orientation="horizontal">
                <Checkbox
                  id="witnessed"
                  checked={witnessed}
                  onCheckedChange={(v) => setWitnessed(!!v)}
                />
                <FieldLabel htmlFor="witnessed" className="font-normal">
                  Tôi đã trực tiếp chứng kiến tại phòng thi
                </FieldLabel>
              </Field>
            )}
          </FieldGroup>
        </form>
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>
            Hủy
          </Button>
          <Button
            type="submit"
            form="notes-form"
            disabled={!valid || busy}
            variant={action === "dismiss" ? "outline" : "default"}
          >
            {busy && <Spinner data-icon="inline-start" />}
            {action === "confirm" ? "Xác nhận vi phạm" : "Bỏ qua cảnh báo"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function useSimpleMutation<T>(
  fn: (v: T) => Promise<unknown>,
  done: string,
  onClose: () => void
) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: fn,
    onSuccess: () => {
      toast.success(done)
      onClose()
      void qc.invalidateQueries({ queryKey: ["incidents"] })
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
}

function DecisionDialog({
  open,
  incidentId,
  onClose,
}: {
  open: boolean
  incidentId: string
  onClose: () => void
}) {
  const [sanction, setSanction] = React.useState("")
  const [notes, setNotes] = React.useState("")
  const m = useSimpleMutation(
    () =>
      unwrap(
        api.POST("/api/v1/incidents/{incident_id}/decision", {
          params: { path: { incident_id: incidentId } },
          body: { sanction, notes: notes || null },
        })
      ),
    "Đã ghi quyết định của hội đồng.",
    onClose
  )
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Quyết định xử lý</DialogTitle>
          <DialogDescription>
            Hình thức xử lý theo quy chế thi, do hội đồng quyết định.
          </DialogDescription>
        </DialogHeader>
        <FieldGroup>
          <Field>
            <FieldLabel htmlFor="sanction">Hình thức xử lý</FieldLabel>
            <Textarea
              id="sanction"
              value={sanction}
              onChange={(e) => setSanction(e.target.value)}
              rows={2}
              placeholder="Ví dụ: Khiển trách, trừ 25% số điểm bài thi"
            />
          </Field>
          <Field>
            <FieldLabel htmlFor="dnotes">Ghi chú</FieldLabel>
            <Textarea
              id="dnotes"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              rows={3}
            />
          </Field>
        </FieldGroup>
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>
            Hủy
          </Button>
          <Button
            disabled={sanction.trim().length < 3 || m.isPending}
            onClick={() => m.mutate(undefined)}
          >
            {m.isPending && <Spinner data-icon="inline-start" />}
            Ghi quyết định
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function AppealDialog({
  open,
  incidentId,
  onClose,
}: {
  open: boolean
  incidentId: string
  onClose: () => void
}) {
  const [text, setText] = React.useState("")
  const m = useSimpleMutation(
    () =>
      unwrap(
        api.POST("/api/v1/incidents/{incident_id}/appeals", {
          params: { path: { incident_id: incidentId } },
          body: { text },
        })
      ),
    "Đã ghi nhận đơn khiếu nại.",
    onClose
  )
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Ghi nhận khiếu nại</DialogTitle>
          <DialogDescription>
            Nhập nội dung đơn khiếu nại của thí sinh. Người giải quyết phải khác
            người đã ra quyết định.
          </DialogDescription>
        </DialogHeader>
        <Field>
          <FieldLabel htmlFor="appeal">Nội dung</FieldLabel>
          <Textarea
            id="appeal"
            value={text}
            onChange={(e) => setText(e.target.value)}
            rows={5}
          />
          <FieldDescription>Tối thiểu 10 ký tự.</FieldDescription>
        </Field>
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>
            Hủy
          </Button>
          <Button
            disabled={text.trim().length < 10 || m.isPending}
            onClick={() => m.mutate(undefined)}
          >
            Ghi nhận
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function AppealDecisionDialog({
  open,
  incidentId,
  appealId,
  onClose,
}: {
  open: boolean
  incidentId: string
  appealId: string | null
  onClose: () => void
}) {
  const [notes, setNotes] = React.useState("")
  const [decision, setDecision] = React.useState<"UPHOLD" | "OVERTURN">(
    "UPHOLD"
  )
  const m = useSimpleMutation(
    () =>
      unwrap(
        api.POST(
          "/api/v1/incidents/{incident_id}/appeals/{appeal_id}/decision",
          {
            params: { path: { incident_id: incidentId, appeal_id: appealId! } },
            body: { decision, notes },
          }
        )
      ),
    "Đã giải quyết khiếu nại.",
    onClose
  )
  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Giải quyết khiếu nại</DialogTitle>
          <DialogDescription>
            Kết luận được lưu kèm chữ ký thời gian trong nhật ký kiểm toán.
          </DialogDescription>
        </DialogHeader>
        <FieldGroup>
          <div
            className="grid grid-cols-2 gap-2"
            role="radiogroup"
            aria-label="Kết luận"
          >
            {(["UPHOLD", "OVERTURN"] as const).map((d) => (
              <Button
                key={d}
                variant={decision === d ? "default" : "outline"}
                role="radio"
                aria-checked={decision === d}
                onClick={() => setDecision(d)}
              >
                {d === "UPHOLD" ? "Giữ nguyên quyết định" : "Hủy bỏ quyết định"}
              </Button>
            ))}
          </div>
          <Field>
            <FieldLabel htmlFor="anotes">Lý do kết luận</FieldLabel>
            <Textarea
              id="anotes"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              rows={4}
            />
          </Field>
        </FieldGroup>
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>
            Hủy
          </Button>
          <Button
            disabled={!appealId || notes.trim().length < 5 || m.isPending}
            onClick={() => m.mutate(undefined)}
          >
            Ghi kết luận
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function WorkspaceSkeleton() {
  return (
    <div className={cn("flex flex-col gap-4 p-6")}>
      <Skeleton className="h-6 w-48" />
      <Skeleton className="h-8 w-96" />
      <Skeleton className="h-16 w-full" />
      <Skeleton className="aspect-video w-full max-w-3xl" />
    </div>
  )
}
