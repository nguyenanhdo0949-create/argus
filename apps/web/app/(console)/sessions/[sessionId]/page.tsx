"use client"

import {
  ArrowLeftIcon,
  DownloadSimpleIcon,
  EyeSlashIcon,
  LockKeyIcon,
  MagicWandIcon,
  PrinterIcon,
  SealCheckIcon,
} from "@phosphor-icons/react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useParams } from "next/navigation"
import * as React from "react"
import { toast } from "sonner"

import { ExamLinkButton } from "@/components/exam/exam-link-button"
import { LinkButton } from "@/components/link-button"
import { SeatMap, seatStates } from "@/components/monitor/seat-map"
import { PageHeader, Panel } from "@/components/page-header"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import {
  Field,
  FieldDescription,
  FieldGroup,
  FieldLabel,
} from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { Spinner } from "@/components/ui/spinner"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { api, downloadFile, errorMessage, unwrap } from "@/lib/api/client"
import { useAuth } from "@/lib/auth"
import { SESSION_ACTIONS, SESSION_STATUS } from "@/lib/domain"
import { fmtDateTime, fmtPct, shortHash } from "@/lib/format"
import { useActiveIncidents, useSeatPlan } from "@/lib/queries"

type TransitionAction =
  | "schedule"
  | "open_checkin"
  | "start"
  | "pause"
  | "resume"
  | "end"
  | "archive"
  | "cancel"

export default function SessionPage() {
  const { sessionId } = useParams<{ sessionId: string }>()
  const q = useQuery({
    queryKey: ["session", sessionId],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/sessions/{session_id}", {
          params: { path: { session_id: sessionId } },
        })
      ),
    refetchInterval: 30_000,
  })
  const s = q.data
  return (
    <div className="flex flex-col gap-6 p-4 lg:p-6">
      <div>
        <LinkButton
          variant="ghost"
          size="sm"
          href={s ? `/exams/${s.exam_id}` : "/exams"}
        >
          <ArrowLeftIcon data-icon="inline-start" />
          {s?.exam_name ?? "Kỳ thi"}
        </LinkButton>
      </div>
      <PageHeader
        title={s ? `Ca ${s.code} — ${s.exam_name}` : "Ca thi"}
        description={
          s && (
            <span className="flex flex-wrap gap-x-4">
              <span className="tabular-nums">
                {fmtDateTime(s.starts_at)} – {fmtDateTime(s.ends_at)}
              </span>
              <span className={SESSION_STATUS[s.status]?.tone}>
                {SESSION_STATUS[s.status]?.label ?? s.status}
              </span>
              <span>{s.candidate_count} thí sinh</span>
            </span>
          )
        }
        actions={s && <Transitions status={s.status} sessionId={sessionId} />}
      />
      <Tabs defaultValue="seats">
        <TabsList>
          <TabsTrigger value="seats">Phòng và chỗ ngồi</TabsTrigger>
          <TabsTrigger value="proctors">Giám thị</TabsTrigger>
          <TabsTrigger value="checkin">Điểm danh</TabsTrigger>
          <TabsTrigger value="integrity">Toàn vẹn và niêm phong</TabsTrigger>
        </TabsList>
        <TabsContent value="seats" className="pt-4">
          <SeatsTab sessionId={sessionId} status={s?.status ?? ""} />
        </TabsContent>
        <TabsContent value="proctors" className="pt-4">
          <ProctorsTab sessionId={sessionId} examId={s?.exam_id ?? ""} />
        </TabsContent>
        <TabsContent value="checkin" className="pt-4">
          <CheckinTab sessionId={sessionId} />
        </TabsContent>
        <TabsContent value="integrity" className="pt-4">
          <IntegrityTab sessionId={sessionId} status={s?.status ?? ""} />
        </TabsContent>
      </Tabs>
    </div>
  )
}

function Transitions({
  status,
  sessionId,
}: {
  status: string
  sessionId: string
}) {
  const { can } = useAuth()
  const qc = useQueryClient()
  const [confirm, setConfirm] = React.useState<TransitionAction | null>(null)
  const m = useMutation({
    mutationFn: (action: TransitionAction) =>
      unwrap(
        api.POST("/api/v1/sessions/{session_id}/transitions", {
          params: { path: { session_id: sessionId } },
          body: { action },
        })
      ),
    onSuccess: (r, a) => {
      toast.success(
        `${SESSION_ACTIONS[a].label}: ca thi chuyển sang ${SESSION_STATUS[r.status]?.label ?? r.status}.`
      )
      setConfirm(null)
      void qc.invalidateQueries({ queryKey: ["session", sessionId] })
      void qc.invalidateQueries({ queryKey: ["sessions"] })
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  const actions = (
    Object.entries(SESSION_ACTIONS) as [
      string,
      (typeof SESSION_ACTIONS)[string],
    ][]
  ).filter(
    ([a, v]) => a !== "seal" && v.from.includes(status) && can(v.perm)
  ) as [TransitionAction, (typeof SESSION_ACTIONS)[string]][]
  return (
    <>
      {actions.map(([a, v]) => (
        <Button
          key={a}
          variant={
            v.danger ? "outline" : a === "start" ? "default" : "secondary"
          }
          disabled={m.isPending}
          onClick={() => (v.danger ? setConfirm(a) : m.mutate(a))}
        >
          {v.label}
        </Button>
      ))}
      <AlertDialog
        open={!!confirm}
        onOpenChange={(o) => !o && setConfirm(null)}
      >
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>
              {confirm && SESSION_ACTIONS[confirm].label}?
            </AlertDialogTitle>
            <AlertDialogDescription>
              {confirm === "end"
                ? "Edge ngừng mở vụ việc mới cho ca này; sự kiện gửi trễ vẫn được nhận cho tới khi niêm phong."
                : "Thao tác được ghi vào nhật ký kiểm toán và không thể hoàn tác."}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Hủy</AlertDialogCancel>
            <AlertDialogAction onClick={() => confirm && m.mutate(confirm)}>
              Đồng ý
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </>
  )
}

function SeatsTab({
  sessionId,
  status,
}: {
  sessionId: string
  status: string
}) {
  const { can } = useAuth()
  const qc = useQueryClient()
  const plan = useSeatPlan(sessionId)
  const incidents = useActiveIncidents(sessionId)
  const rooms = useQuery({
    queryKey: ["rooms"],
    queryFn: () => unwrap(api.GET("/api/v1/rooms")),
  })
  const [picked, setPicked] = React.useState<Set<string> | null>(null)
  const allocated = new Set((plan.data?.rooms ?? []).map((r) => r.room_id))
  const selection = picked ?? allocated
  const [separate, setSeparate] = React.useState(true)
  const [busyPdf, setBusyPdf] = React.useState(false)
  const [report, setReport] = React.useState<{
    rooms: Record<string, unknown>[]
    assigned: number
    hard_constraint_violations: string[]
    messages: string[]
  } | null>(null)
  const editable =
    ["DRAFT", "SCHEDULED", "CHECK_IN"].includes(status) && can("exam.plan")
  // Ứng dụng thi (CBT/Remote): chỉ cấp khi ca đang điểm danh hoặc đang thi
  const canIssue =
    ["CHECK_IN", "IN_PROGRESS"].includes(status) && can("checkin.operate")

  const setRooms = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/sessions/{session_id}/rooms", {
          params: { path: { session_id: sessionId } },
          body: { room_ids: [...selection] },
        })
      ),
    onSuccess: () => {
      toast.success("Đã cập nhật phòng thi của ca.")
      setPicked(null)
      void qc.invalidateQueries({ queryKey: ["seat-plan", sessionId] })
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  const allocate = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/sessions/{session_id}/allocate-seats", {
          params: { path: { session_id: sessionId } },
          body: {
            separate_groups: separate,
            min_conflict_distance_m: 2.0,
            neighbor_distance_m: 1.6,
            time_limit_s: 20,
          },
        })
      ),
    onSuccess: (r) => {
      setReport(r)
      toast.success(`Đã xếp chỗ ${r.assigned} thí sinh.`)
      void qc.invalidateQueries({ queryKey: ["seat-plan", sessionId] })
      void qc.invalidateQueries({ queryKey: ["session", sessionId] })
    },
    onError: (e) => toast.error(errorMessage(e)),
  })

  return (
    <div className="flex flex-col gap-6">
      {editable && (
        <div className="grid gap-6 lg:grid-cols-2">
          <Panel
            title="Phòng của ca thi"
            actions={
              <Button
                size="sm"
                variant="outline"
                disabled={setRooms.isPending || picked === null}
                onClick={() => setRooms.mutate()}
              >
                Lưu phòng
              </Button>
            }
          >
            <ul className="grid gap-2 sm:grid-cols-2">
              {(rooms.data ?? []).map((r) => (
                <li key={r.id}>
                  <label className="flex items-center gap-2 border p-2 text-sm hover:bg-accent">
                    <Checkbox
                      checked={selection.has(r.id)}
                      onCheckedChange={(v) => {
                        const n = new Set(selection)
                        if (v) n.add(r.id)
                        else n.delete(r.id)
                        setPicked(n)
                      }}
                    />
                    <span className="font-medium">{r.code}</span>
                    <span className="truncate text-muted-foreground">
                      {r.name}
                    </span>
                    <span className="ml-auto text-muted-foreground tabular-nums">
                      {r.seat_count} ghế
                    </span>
                  </label>
                </li>
              ))}
            </ul>
          </Panel>
          <Panel
            title="Xếp chỗ tối ưu (CP-SAT)"
            actions={
              <Button
                size="sm"
                disabled={allocate.isPending || allocated.size === 0}
                onClick={() => allocate.mutate()}
              >
                {allocate.isPending ? (
                  <Spinner data-icon="inline-start" />
                ) : (
                  <MagicWandIcon data-icon="inline-start" />
                )}
                Chạy xếp chỗ
              </Button>
            }
          >
            <p className="text-sm text-muted-foreground">
              Ràng buộc cứng: hai ghế kề nhau (kể cả chéo) không cùng mã đề, mỗi
              ghế một thí sinh, chỗ ưu tiên cho thí sinh cần hỗ trợ. Mục tiêu
              mềm: tách thí sinh cùng lớp, cân bằng mã đề.
            </p>
            <label className="flex items-center gap-2 text-sm">
              <Checkbox
                checked={separate}
                onCheckedChange={(v) => setSeparate(!!v)}
              />
              Tách thí sinh cùng lớp ra xa nhau
            </label>
            {report && (
              <div className="flex flex-col gap-2 text-sm">
                {report.hard_constraint_violations.length > 0 ? (
                  <Alert variant="destructive">
                    <AlertTitle>Vi phạm ràng buộc cứng</AlertTitle>
                    <AlertDescription>
                      {report.hard_constraint_violations.join("; ")}
                    </AlertDescription>
                  </Alert>
                ) : (
                  <p className="text-ok">
                    Không vi phạm ràng buộc cứng nào (đã kiểm tra lại độc lập
                    với bộ giải).
                  </p>
                )}
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>Phòng</TableHead>
                      <TableHead>Kết quả</TableHead>
                      <TableHead className="text-right">
                        Cùng lớp kề nhau
                      </TableHead>
                      <TableHead className="text-right">
                        Thời gian giải
                      </TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {report.rooms.map((r) => (
                      <TableRow key={String(r.room_id)}>
                        <TableCell className="font-mono text-xs">
                          {String(r.room_id).slice(0, 8)}
                        </TableCell>
                        <TableCell>{String(r.status)}</TableCell>
                        <TableCell className="text-right tabular-nums">
                          {String(r.group_adjacencies)}
                        </TableCell>
                        <TableCell className="text-right tabular-nums">
                          {String(r.solve_time_s)} s
                        </TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
                {report.messages.map((m) => (
                  <p key={m} className="text-muted-foreground">
                    {m}
                  </p>
                ))}
              </div>
            )}
          </Panel>
        </div>
      )}
      {(plan.data?.rooms ?? []).some((r) => r.seats.length > 0) && (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-sm text-muted-foreground">
            Bản in: mỗi phòng một trang sơ đồ để dán cửa phòng, kèm danh sách ký
            tên theo số báo danh.
          </p>
          <Button
            variant="outline"
            size="sm"
            disabled={busyPdf}
            onClick={async () => {
              setBusyPdf(true)
              try {
                await downloadFile(
                  `/api/v1/sessions/${sessionId}/seat-plan.pdf`,
                  `so-do-phong-thi-${sessionId.slice(0, 8)}.pdf`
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
              <PrinterIcon data-icon="inline-start" />
            )}
            Tải sơ đồ phòng (PDF)
          </Button>
        </div>
      )}
      <div className="grid gap-6 lg:grid-cols-2">
        {(plan.data?.rooms ?? []).map((room) => {
          const states = seatStates(
            room.seats,
            (incidents.data ?? []).filter((i) => i.room_id === room.room_id)
          )
          return (
            <Panel
              key={room.room_id}
              title={`${room.code} — ${room.name}`}
              actions={
                <span className="text-xs text-muted-foreground tabular-nums">
                  {room.seats.length} thí sinh
                </span>
              }
            >
              {room.seats.length ? (
                <div className="bg-instrument p-3">
                  <SeatMap
                    states={states}
                    label={`Sơ đồ chỗ ngồi phòng ${room.code}`}
                  />
                </div>
              ) : (
                <p className="text-sm text-muted-foreground">
                  Chưa xếp chỗ cho phòng này.
                </p>
              )}
              {room.seats.length > 0 && (
                <details>
                  <summary className="cursor-pointer text-sm text-muted-foreground">
                    Danh sách chỗ ngồi
                  </summary>
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Ghế</TableHead>
                        <TableHead>Thí sinh</TableHead>
                        <TableHead className="hidden xl:table-cell">
                          Lớp
                        </TableHead>
                        <TableHead>Mã đề</TableHead>
                        {canIssue && (
                          <TableHead className="text-right">
                            Ứng dụng thi
                          </TableHead>
                        )}
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {[...room.seats]
                        .sort((a, b) => a.row - b.row || a.col - b.col)
                        .map((s) => (
                          <TableRow key={s.seat_id}>
                            <TableCell className="font-mono">
                              {s.label}
                            </TableCell>
                            <TableCell>
                              {s.candidate_name}{" "}
                              <span className="font-mono text-xs text-muted-foreground">
                                {s.candidate_code}
                              </span>
                            </TableCell>
                            <TableCell className="hidden xl:table-cell">
                              {s.class_group ?? "—"}
                            </TableCell>
                            <TableCell className="font-mono">
                              {s.variant ?? "—"}
                            </TableCell>
                            {canIssue && (
                              <TableCell className="text-right">
                                {s.status === "CHECKED_IN" ? (
                                  <ExamLinkButton
                                    sessionId={sessionId}
                                    seatAssignmentId={s.seat_assignment_id}
                                    candidate={`${s.candidate_code} — ${s.candidate_name}`}
                                  />
                                ) : (
                                  <span className="text-muted-foreground">
                                    —
                                    <span className="sr-only">
                                      Chưa điểm danh
                                    </span>
                                  </span>
                                )}
                              </TableCell>
                            )}
                          </TableRow>
                        ))}
                    </TableBody>
                  </Table>
                </details>
              )}
            </Panel>
          )
        })}
      </div>
    </div>
  )
}

type ProctorRow = {
  id: string
  user_id: string
  name: string
  username: string
  room_id: string
  room_code?: string
  duty: string
}

function ProctorsTab({
  sessionId,
  examId,
}: {
  sessionId: string
  examId: string
}) {
  const { can } = useAuth()
  const qc = useQueryClient()
  const list = useQuery({
    queryKey: ["proctors", sessionId],
    queryFn: async () =>
      (await unwrap(
        api.GET("/api/v1/sessions/{session_id}/proctors", {
          params: { path: { session_id: sessionId } },
        })
      )) as unknown as ProctorRow[],
  })
  const users = useQuery({
    queryKey: ["users"],
    queryFn: () => unwrap(api.GET("/api/v1/admin/users")),
    enabled: can("user.manage") || can("exam.plan"),
    retry: false,
  })
  const proctorIds = (users.data ?? [])
    .filter((u) =>
      (u.grants ?? []).some((g) => (g as { role?: string }).role === "PROCTOR")
    )
    .map((u) => u.id)
  const [result, setResult] = React.useState<{
    status: string
    reasons?: string[]
    load_spread?: number
    assignments?: unknown
  } | null>(null)
  const optimize = useMutation({
    mutationFn: (apply: boolean) =>
      unwrap(
        api.POST("/api/v1/exams/{exam_id}/assign-proctors", {
          params: { path: { exam_id: examId } },
          // 30 s: đủ người thì thường xong dưới 1 s; kịch bản chặt (ít giám thị dư) cần CP-SAT lâu hơn
          body: {
            session_ids: [sessionId],
            proctor_user_ids: proctorIds,
            required_per_room: 2,
            max_pair_repeats: 1,
            building_gap_min: 30,
            time_limit_s: 30,
            apply,
            seed: null,
          },
        })
      ) as Promise<{
        status: string
        reasons?: string[]
        load_spread?: number
      }>,
    onSuccess: (r, apply) => {
      setResult(r)
      if (apply && r.status !== "INFEASIBLE") {
        toast.success("Đã áp dụng phân công giám thị.")
        void qc.invalidateQueries({ queryKey: ["proctors", sessionId] })
      }
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
      <Panel title="Giám thị được phân công">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Họ tên</TableHead>
              <TableHead>Tài khoản</TableHead>
              <TableHead>Phòng</TableHead>
              <TableHead>Nhiệm vụ</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {(list.data ?? []).map((p) => (
              <TableRow key={p.id}>
                <TableCell>{p.name}</TableCell>
                <TableCell className="font-mono text-xs">
                  {p.username}
                </TableCell>
                <TableCell>{p.room_code ?? p.room_id.slice(0, 8)}</TableCell>
                <TableCell>
                  <Badge variant="outline">
                    {p.duty === "GT1"
                      ? "Giám thị 1"
                      : p.duty === "GT2"
                        ? "Giám thị 2"
                        : "Giám sát hành lang"}
                  </Badge>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        {!list.isLoading && !list.data?.length && (
          <p className="text-sm text-muted-foreground">
            Chưa phân công giám thị.
          </p>
        )}
      </Panel>
      {can("exam.plan") && (
        <Panel title="Phân công tối ưu">
          <p className="text-sm text-muted-foreground">
            Mỗi phòng 2 giám thị; không ai coi hai phòng trùng giờ; một cặp
            không coi chung quá 1 lần; không coi thi lớp mình chủ nhiệm hay môn
            mình dạy; cân bằng tải. Nếu vô nghiệm, hệ thống giải thích ràng buộc
            nào xung đột.
          </p>
          <div className="flex gap-2">
            <Button
              variant="outline"
              disabled={optimize.isPending || proctorIds.length === 0}
              onClick={() => optimize.mutate(false)}
            >
              Thử phương án
            </Button>
            <Button
              disabled={optimize.isPending || proctorIds.length === 0}
              onClick={() => optimize.mutate(true)}
            >
              {optimize.isPending && <Spinner data-icon="inline-start" />}
              Áp dụng phân công
            </Button>
          </div>
          {proctorIds.length === 0 && (
            <p className="text-sm text-muted-foreground">
              Không đọc được danh sách giám thị (cần quyền quản lý người dùng).
            </p>
          )}
          {result && (
            <div className="flex flex-col gap-1 text-sm">
              <p>
                Kết quả: <span className="font-medium">{result.status}</span>
                {result.load_spread != null && (
                  <span className="text-muted-foreground">
                    {" "}
                    — chênh lệch tải {result.load_spread}
                  </span>
                )}
              </p>
              {result.reasons?.map((r) => (
                <p key={r} className="text-sev-high">
                  {r}
                </p>
              ))}
            </div>
          )}
        </Panel>
      )}
    </div>
  )
}

function CheckinTab({ sessionId }: { sessionId: string }) {
  const { can } = useAuth()
  const qc = useQueryClient()
  const plan = useSeatPlan(sessionId)
  const all = (plan.data?.rooms ?? []).flatMap((r) => r.seats)
  const done = all.filter((s) => s.status === "CHECKED_IN").length
  const m = useMutation({
    mutationFn: (f: FormData) =>
      unwrap(
        api.POST("/api/v1/sessions/{session_id}/check-in/manual", {
          params: { path: { session_id: sessionId } },
          body: {
            candidate_code: String(f.get("code")).trim(),
            notes: String(f.get("notes")).trim(),
          },
        })
      ),
    onSuccess: () => {
      toast.success("Đã điểm danh thủ công (ghi rõ lý do trong nhật ký).")
      void qc.invalidateQueries({ queryKey: ["seat-plan", sessionId] })
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <Panel title="Tiến độ điểm danh">
        <p className="text-3xl font-semibold tabular-nums">
          {done}
          <span className="text-lg text-muted-foreground">/{all.length}</span>
        </p>
        <p className="text-sm text-muted-foreground">
          Thí sinh điểm danh tại kiosk bằng khuôn mặt (xác thực 1:1 + kiểm tra
          sống). Trường hợp đặc biệt dùng điểm danh thủ công.
        </p>
        <LinkButton
          variant="outline"
          href={`/kiosk/${sessionId}`}
          className="self-start"
        >
          Mở kiosk điểm danh
        </LinkButton>
      </Panel>
      {can("checkin.operate") && (
        <Panel title="Điểm danh thủ công">
          <form
            onSubmit={(e) => {
              e.preventDefault()
              m.mutate(new FormData(e.currentTarget))
              e.currentTarget.reset()
            }}
          >
            <FieldGroup>
              <Field>
                <FieldLabel htmlFor="ccode">Số báo danh</FieldLabel>
                <Input id="ccode" name="code" required className="font-mono" />
              </Field>
              <Field>
                <FieldLabel htmlFor="cnotes">Lý do</FieldLabel>
                <Input
                  id="cnotes"
                  name="notes"
                  required
                  minLength={5}
                  placeholder="Ví dụ: chưa đăng ký khuôn mặt, đối chiếu CCCD"
                />
                <FieldDescription>
                  Bắt buộc — điểm danh thủ công luôn được kiểm toán.
                </FieldDescription>
              </Field>
              <Button
                type="submit"
                disabled={m.isPending}
                className="self-start"
              >
                Điểm danh
              </Button>
            </FieldGroup>
          </form>
        </Panel>
      )}
    </div>
  )
}

type Tier = "RED" | "ORANGE" | "YELLOW" | "GREEN"
const TIER: Record<
  Tier,
  { label: string; variant: "critical" | "high" | "medium" | "ok" }
> = {
  RED: { label: "Đỏ — xem xét ngay", variant: "critical" },
  ORANGE: { label: "Cam — cần xem lại", variant: "high" },
  YELLOW: { label: "Vàng — theo dõi", variant: "medium" },
  GREEN: { label: "Xanh — bình thường", variant: "ok" },
}

function IntegrityTab({
  sessionId,
  status,
}: {
  sessionId: string
  status: string
}) {
  const { can } = useAuth()
  const qc = useQueryClient()
  const report = useQuery({
    queryKey: ["integrity", sessionId],
    queryFn: async () =>
      (await unwrap(
        api.GET("/api/v1/sessions/{session_id}/integrity-report", {
          params: { path: { session_id: sessionId } },
        })
      )) as unknown as {
        candidate_id: string
        candidate_code: string
        candidate_name: string
        tier: Tier
        p_max: number
      }[],
    enabled: can("report.export"),
  })
  const seal = useQuery({
    queryKey: ["seal", sessionId],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/sessions/{session_id}/seal", {
          params: { path: { session_id: sessionId } },
        })
      ),
    enabled: ["SEALED", "ARCHIVED"].includes(status),
    retry: false,
  })
  const build = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/sessions/{session_id}/integrity-report", {
          params: { path: { session_id: sessionId } },
        })
      ),
    onSuccess: () => {
      toast.success("Đã lập báo cáo toàn vẹn theo thí sinh.")
      void qc.invalidateQueries({ queryKey: ["integrity", sessionId] })
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  const doSeal = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/sessions/{session_id}/seal", {
          params: { path: { session_id: sessionId } },
        })
      ),
    onSuccess: () => {
      toast.success(
        "Đã niêm phong: gốc Merkle của mọi bằng chứng đã được ký Ed25519."
      )
      void qc.invalidateQueries({ queryKey: ["session", sessionId] })
      void qc.invalidateQueries({ queryKey: ["seal", sessionId] })
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  const [busyZip, setBusyZip] = React.useState<"full" | "redacted" | null>(null)
  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
      <Panel
        title="Báo cáo toàn vẹn theo thí sinh"
        actions={
          can("analytics.run") && (
            <Button
              size="sm"
              variant="outline"
              disabled={build.isPending}
              onClick={() => build.mutate()}
            >
              Lập lại báo cáo
            </Button>
          )
        }
      >
        <p className="text-sm text-muted-foreground">
          Phân tầng theo xác suất hợp nhất cao nhất trong ca và vụ việc đã xác
          nhận. Đây là gợi ý xem xét, không phải kết luận vi phạm.
        </p>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Thí sinh</TableHead>
              <TableHead>Tầng</TableHead>
              <TableHead className="text-right">P cao nhất</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {(report.data ?? []).map((r) => (
              <TableRow key={r.candidate_id}>
                <TableCell>
                  {r.candidate_name}{" "}
                  <span className="font-mono text-xs text-muted-foreground">
                    {r.candidate_code}
                  </span>
                </TableCell>
                <TableCell>
                  <Badge variant={TIER[r.tier]?.variant}>
                    {TIER[r.tier]?.label ?? r.tier}
                  </Badge>
                </TableCell>
                <TableCell className="text-right tabular-nums">
                  {fmtPct(r.p_max)}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        {!report.isLoading && !report.data?.length && (
          <p className="text-sm text-muted-foreground">
            Chưa có báo cáo. Bấm &quot;Lập lại báo cáo&quot; sau khi ca thi kết
            thúc.
          </p>
        )}
      </Panel>
      <Panel title="Niêm phong bằng chứng">
        <p className="text-sm text-muted-foreground">
          Niêm phong tính cây Merkle (RFC 9162) trên mã băm của mọi bằng chứng
          và ký Ed25519. Sau đó không thể thêm hay sửa bằng chứng; bất kỳ ai có
          khóa công khai đều kiểm chứng được gói bằng chứng.
        </p>
        {seal.data ? (
          <dl className="grid grid-cols-[8rem_1fr] gap-y-1 text-sm">
            <dt className="text-muted-foreground">Gốc Merkle</dt>
            <dd
              className="truncate font-mono text-xs"
              title={seal.data.merkle_root}
            >
              {shortHash(seal.data.merkle_root, 24)}
            </dd>
            <dt className="text-muted-foreground">Số lá</dt>
            <dd className="tabular-nums">{seal.data.leaf_count}</dd>
            <dt className="text-muted-foreground">Ký lúc</dt>
            <dd className="tabular-nums">{fmtDateTime(seal.data.signed_at)}</dd>
            <dt className="text-muted-foreground">Chữ ký</dt>
            <dd
              className={
                seal.data.valid
                  ? "flex items-center gap-1 text-ok"
                  : "text-sev-critical"
              }
            >
              {seal.data.valid ? <SealCheckIcon /> : null}
              {seal.data.valid ? "Hợp lệ" : "KHÔNG hợp lệ"}
            </dd>
          </dl>
        ) : (
          can("session.seal") && (
            <Button
              className="self-start"
              disabled={status !== "ENDED" || doSeal.isPending}
              onClick={() => doSeal.mutate()}
            >
              {doSeal.isPending ? (
                <Spinner data-icon="inline-start" />
              ) : (
                <LockKeyIcon data-icon="inline-start" />
              )}
              Niêm phong ca thi
            </Button>
          )
        )}
        {status !== "ENDED" && !seal.data && (
          <p className="text-xs text-muted-foreground">
            Chỉ niêm phong được khi ca thi đã kết thúc.
          </p>
        )}
        {seal.data && can("evidence.export") && (
          <div className="flex flex-col gap-2">
            <div className="flex flex-wrap gap-2">
              <Button
                variant="outline"
                disabled={busyZip !== null}
                onClick={async () => {
                  setBusyZip("full")
                  try {
                    await downloadFile(
                      `/api/v1/sessions/${sessionId}/evidence-package`,
                      `goi-bang-chung-${sessionId.slice(0, 8)}.zip`
                    )
                  } catch (e) {
                    toast.error(errorMessage(e))
                  } finally {
                    setBusyZip(null)
                  }
                }}
              >
                {busyZip === "full" ? (
                  <Spinner data-icon="inline-start" />
                ) : (
                  <DownloadSimpleIcon data-icon="inline-start" />
                )}
                Tải gói bằng chứng
              </Button>
              <Button
                variant="outline"
                disabled={busyZip !== null}
                onClick={async () => {
                  setBusyZip("redacted")
                  try {
                    await downloadFile(
                      `/api/v1/sessions/${sessionId}/evidence-package?redact=true`,
                      `goi-bang-chung-${sessionId.slice(0, 8)}-lam-mo.zip`
                    )
                  } catch (e) {
                    toast.error(errorMessage(e))
                  } finally {
                    setBusyZip(null)
                  }
                }}
              >
                {busyZip === "redacted" ? (
                  <Spinner data-icon="inline-start" />
                ) : (
                  <EyeSlashIcon data-icon="inline-start" />
                )}
                Tải bản làm mờ
              </Button>
            </div>
            <p className="text-xs text-muted-foreground">
              Bản làm mờ dùng khi cung cấp ra ngoài (khiếu nại, cơ quan chức
              năng): khuôn mặt người không liên quan bị che, không kèm âm thanh.
              Hãy xem lại trước khi gửi.
            </p>
          </div>
        )}
      </Panel>
    </div>
  )
}
