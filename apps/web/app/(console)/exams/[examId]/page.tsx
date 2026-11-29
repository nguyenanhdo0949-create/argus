"use client"

import { ArrowLeftIcon, PlusIcon, ShuffleIcon } from "@phosphor-icons/react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useParams, useRouter } from "next/navigation"
import * as React from "react"
import { toast } from "sonner"

import { LinkButton } from "@/components/link-button"
import { PageHeader, Panel } from "@/components/page-header"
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
import { Input } from "@/components/ui/input"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { api, errorMessage, unwrap } from "@/lib/api/client"
import { useAuth } from "@/lib/auth"
import { SESSION_STATUS } from "@/lib/domain"
import { fmtDateTime } from "@/lib/format"
import { roundedVnLocal, vnLocalToIso } from "@/lib/time"

export default function ExamDetailPage() {
  const { examId } = useParams<{ examId: string }>()
  const router = useRouter()
  const { can } = useAuth()
  const qc = useQueryClient()
  const exams = useQuery({
    queryKey: ["exams"],
    queryFn: () => unwrap(api.GET("/api/v1/exams")),
  })
  const exam = exams.data?.find((e) => e.id === examId)
  const sessions = useQuery({
    queryKey: ["sessions", "exam", examId],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/sessions", { params: { query: { exam_id: examId } } })
      ),
  })
  const variants = useQuery({
    queryKey: ["variants", examId],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/exams/{exam_id}/variants", {
          params: { path: { exam_id: examId } },
        })
      ),
  })
  const [openSession, setOpenSession] = React.useState(false)
  const [count, setCount] = React.useState(4)
  const [shuffle, setShuffle] = React.useState(true)
  const gen = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/exams/{exam_id}/variants/generate", {
          params: { path: { exam_id: examId } },
          body: { count, shuffle_options: shuffle, seed: null },
        })
      ),
    onSuccess: () => {
      toast.success(
        `Đã sinh ${count} mã đề (xáo trộn có hạt giống, ghi vào nhật ký).`
      )
      void qc.invalidateQueries({ queryKey: ["variants", examId] })
    },
    onError: (e) => toast.error(errorMessage(e)),
  })

  return (
    <div className="flex flex-col gap-6 p-4 lg:p-6">
      <div>
        <LinkButton variant="ghost" size="sm" href="/exams">
          <ArrowLeftIcon data-icon="inline-start" />
          Kỳ thi
        </LinkButton>
      </div>
      <PageHeader
        title={exam ? `${exam.code} — ${exam.name}` : "Kỳ thi"}
        description={
          exam
            ? `Môn ${exam.subject ?? "chưa ghi"}, ${exam.question_count ?? "?"} câu, ${exam.option_count} phương án.`
            : undefined
        }
        actions={
          can("exam.plan") && (
            <Button onClick={() => setOpenSession(true)}>
              <PlusIcon data-icon="inline-start" />
              Tạo ca thi
            </Button>
          )
        }
      />
      <div className="grid gap-6 xl:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
        <Panel title="Ca thi">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Ca</TableHead>
                <TableHead>Bắt đầu</TableHead>
                <TableHead>Kết thúc</TableHead>
                <TableHead>Trạng thái</TableHead>
                <TableHead className="text-right">Thí sinh</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {(sessions.data ?? []).map((s) => (
                <TableRow
                  key={s.id}
                  className="cursor-pointer"
                  tabIndex={0}
                  onClick={() => router.push(`/sessions/${s.id}`)}
                  onKeyDown={(e) =>
                    e.key === "Enter" && router.push(`/sessions/${s.id}`)
                  }
                >
                  <TableCell className="font-mono">{s.code}</TableCell>
                  <TableCell className="tabular-nums">
                    {fmtDateTime(s.starts_at)}
                  </TableCell>
                  <TableCell className="tabular-nums">
                    {fmtDateTime(s.ends_at)}
                  </TableCell>
                  <TableCell className={SESSION_STATUS[s.status]?.tone}>
                    {SESSION_STATUS[s.status]?.label ?? s.status}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">
                    {s.candidate_count}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          {!sessions.isLoading && !sessions.data?.length && (
            <p className="text-sm text-muted-foreground">
              Chưa có ca thi. Tạo ca thi rồi xếp phòng và xếp chỗ.
            </p>
          )}
        </Panel>
        <Panel
          title="Mã đề"
          actions={
            can("exam.plan") && (
              <div className="flex items-center gap-2">
                <Input
                  type="number"
                  min={1}
                  max={26}
                  value={count}
                  onChange={(e) => setCount(Number(e.target.value))}
                  className="h-7 w-16"
                  aria-label="Số mã đề"
                />
                <label className="flex items-center gap-1.5 text-xs">
                  <Checkbox
                    checked={shuffle}
                    onCheckedChange={(v) => setShuffle(!!v)}
                  />
                  Đảo phương án
                </label>
                <Button
                  size="sm"
                  variant="outline"
                  disabled={gen.isPending}
                  onClick={() => gen.mutate()}
                >
                  <ShuffleIcon data-icon="inline-start" />
                  Sinh mã đề
                </Button>
              </div>
            )
          }
        >
          <p className="text-sm text-muted-foreground">
            Các mã đề được xếp sao cho hai thí sinh kề nhau (cả chéo) không cùng
            mã — cần ít nhất 4 mã đề cho lưới ghế thông thường.
          </p>
          <ul className="flex flex-col gap-2">
            {(variants.data ?? []).map((v) => (
              <li
                key={v.id}
                className="flex items-baseline gap-3 border-b pb-2 text-sm last:border-b-0"
              >
                <span className="w-10 font-mono font-semibold">{v.code}</span>
                <span className="truncate font-mono text-xs text-muted-foreground">
                  Thứ tự câu:{" "}
                  {(v.question_order ?? [])
                    .slice(0, 16)
                    .map((q) => q + 1)
                    .join(" ")}
                  {(v.question_order?.length ?? 0) > 16 && " …"}
                </span>
              </li>
            ))}
          </ul>
        </Panel>
      </div>
      <CreateSessionDialog
        examId={examId}
        open={openSession}
        onOpenChange={setOpenSession}
        onCreated={(id) => router.push(`/sessions/${id}`)}
      />
    </div>
  )
}

function CreateSessionDialog({
  examId,
  open,
  onOpenChange,
  onCreated,
}: {
  examId: string
  open: boolean
  onOpenChange: (v: boolean) => void
  onCreated: (id: string) => void
}) {
  const qc = useQueryClient()
  const m = useMutation({
    mutationFn: (f: FormData) =>
      unwrap(
        api.POST("/api/v1/exams/{exam_id}/sessions", {
          params: { path: { exam_id: examId } },
          body: {
            code: String(f.get("code")).trim(),
            starts_at: vnLocalToIso(String(f.get("start"))),
            ends_at: vnLocalToIso(String(f.get("end"))),
          },
        })
      ),
    onSuccess: (s) => {
      toast.success(`Đã tạo ca ${s.code}.`)
      void qc.invalidateQueries({ queryKey: ["sessions"] })
      onOpenChange(false)
      onCreated(s.id)
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Tạo ca thi</DialogTitle>
          <DialogDescription>
            Giờ theo giờ Việt Nam (UTC+7). Hệ thống kiểm tra trùng lịch phòng và
            giám thị.
          </DialogDescription>
        </DialogHeader>
        <form
          id="session-form"
          onSubmit={(e) => {
            e.preventDefault()
            m.mutate(new FormData(e.currentTarget))
          }}
        >
          <FieldGroup>
            <Field>
              <FieldLabel htmlFor="scode">Mã ca</FieldLabel>
              <Input
                id="scode"
                name="code"
                required
                defaultValue="CA1"
                maxLength={16}
              />
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field>
                <FieldLabel htmlFor="start">Bắt đầu</FieldLabel>
                <Input
                  id="start"
                  name="start"
                  type="datetime-local"
                  required
                  defaultValue={roundedVnLocal(60)}
                />
              </Field>
              <Field>
                <FieldLabel htmlFor="end">Kết thúc</FieldLabel>
                <Input
                  id="end"
                  name="end"
                  type="datetime-local"
                  required
                  defaultValue={roundedVnLocal(150)}
                />
              </Field>
            </div>
            <FieldDescription>
              Sau khi tạo: chọn phòng, chạy xếp chỗ tối ưu, phân công giám thị
              rồi lên lịch.
            </FieldDescription>
          </FieldGroup>
        </form>
        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Hủy
          </Button>
          <Button type="submit" form="session-form" disabled={m.isPending}>
            Tạo ca thi
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
