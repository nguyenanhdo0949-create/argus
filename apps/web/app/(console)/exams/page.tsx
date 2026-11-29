"use client"

import { PlusIcon } from "@phosphor-icons/react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { useRouter } from "next/navigation"
import * as React from "react"
import { toast } from "sonner"

import { PageHeader } from "@/components/page-header"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import {
  Empty,
  EmptyDescription,
  EmptyHeader,
  EmptyTitle,
} from "@/components/ui/empty"
import {
  Field,
  FieldDescription,
  FieldGroup,
  FieldLabel,
} from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import { api, errorMessage, unwrap } from "@/lib/api/client"
import { useAuth } from "@/lib/auth"
import { SESSION_STATUS } from "@/lib/domain"
import { fmtDateTime } from "@/lib/format"
import type { Session } from "@/lib/queries"

const MODE: Record<string, string> = {
  HALL: "Thi giấy tại phòng",
  CBT: "Thi trên máy",
  REMOTE: "Thi từ xa",
}

export default function ExamsPage() {
  const router = useRouter()
  const { can } = useAuth()
  const [open, setOpen] = React.useState(false)
  const exams = useQuery({
    queryKey: ["exams"],
    queryFn: () => unwrap(api.GET("/api/v1/exams")),
  })
  const sessions = useQuery({
    queryKey: ["sessions", "all"],
    queryFn: () => unwrap(api.GET("/api/v1/sessions")),
  })
  const byExam = React.useMemo(() => {
    const m = new Map<string, Session[]>()
    for (const s of sessions.data ?? [])
      m.set(s.exam_id, [...(m.get(s.exam_id) ?? []), s])
    return m
  }, [sessions.data])

  return (
    <div className="flex flex-col gap-6 p-4 lg:p-6">
      <PageHeader
        title="Kỳ thi và ca thi"
        description="Tạo kỳ thi, sinh mã đề, lên lịch ca thi rồi xếp phòng, xếp chỗ và phân công giám thị."
        actions={
          can("exam.plan") && (
            <Button onClick={() => setOpen(true)}>
              <PlusIcon data-icon="inline-start" />
              Tạo kỳ thi
            </Button>
          )
        }
      />
      <div className="border">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="w-28">Mã</TableHead>
              <TableHead>Tên kỳ thi</TableHead>
              <TableHead className="w-44">Hình thức</TableHead>
              <TableHead className="w-28 text-right">Số câu</TableHead>
              <TableHead className="w-24">Đáp án</TableHead>
              <TableHead>Ca gần nhất</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {exams.isLoading && (
              <TableRow>
                <TableCell colSpan={6}>
                  <Skeleton className="h-5" />
                </TableCell>
              </TableRow>
            )}
            {(exams.data ?? []).map((e) => {
              const list = (byExam.get(e.id) ?? []).sort(
                (a, b) => +new Date(b.starts_at) - +new Date(a.starts_at)
              )
              const latest = list[0]
              return (
                <TableRow
                  key={e.id}
                  tabIndex={0}
                  className="cursor-pointer"
                  onClick={() => router.push(`/exams/${e.id}`)}
                  onKeyDown={(ev) =>
                    ev.key === "Enter" && router.push(`/exams/${e.id}`)
                  }
                >
                  <TableCell className="font-mono">{e.code}</TableCell>
                  <TableCell className="font-medium">{e.name}</TableCell>
                  <TableCell>{MODE[e.mode] ?? e.mode}</TableCell>
                  <TableCell className="text-right tabular-nums">
                    {e.question_count ?? "—"}
                  </TableCell>
                  <TableCell>
                    {e.has_answer_key ? (
                      <Badge variant="ok">Có</Badge>
                    ) : (
                      <Badge variant="outline">Chưa</Badge>
                    )}
                  </TableCell>
                  <TableCell>
                    {latest ? (
                      <span className="flex items-center gap-2 text-sm">
                        <span className="font-mono">{latest.code}</span>
                        <span className="text-muted-foreground tabular-nums">
                          {fmtDateTime(latest.starts_at)}
                        </span>
                        <span className={SESSION_STATUS[latest.status]?.tone}>
                          {SESSION_STATUS[latest.status]?.label}
                        </span>
                        {list.length > 1 && (
                          <span className="text-muted-foreground">
                            +{list.length - 1} ca
                          </span>
                        )}
                      </span>
                    ) : (
                      <span className="text-sm text-muted-foreground">
                        Chưa có ca thi
                      </span>
                    )}
                  </TableCell>
                </TableRow>
              )
            })}
          </TableBody>
        </Table>
        {!exams.isLoading && !exams.data?.length && (
          <Empty className="border-0 border-t">
            <EmptyHeader>
              <EmptyTitle>Chưa có kỳ thi nào</EmptyTitle>
              <EmptyDescription>
                Tạo kỳ thi đầu tiên để bắt đầu lên lịch ca thi.
              </EmptyDescription>
            </EmptyHeader>
          </Empty>
        )}
      </div>
      <CreateExamDialog
        open={open}
        onOpenChange={setOpen}
        onCreated={(id) => router.push(`/exams/${id}`)}
      />
    </div>
  )
}

function CreateExamDialog({
  open,
  onOpenChange,
  onCreated,
}: {
  open: boolean
  onOpenChange: (v: boolean) => void
  onCreated: (id: string) => void
}) {
  const qc = useQueryClient()
  const [mode, setMode] = React.useState<"HALL" | "CBT" | "REMOTE">("HALL")
  const m = useMutation({
    mutationFn: (f: FormData) =>
      unwrap(
        api.POST("/api/v1/exams", {
          body: {
            code: String(f.get("code")).trim(),
            name: String(f.get("name")).trim(),
            subject: String(f.get("subject") || "").trim() || null,
            mode,
            question_count: f.get("qc") ? Number(f.get("qc")) : null,
            option_count: Number(f.get("oc") || 4),
            answer_key:
              String(f.get("key") || "")
                .trim()
                .toUpperCase() || null,
          },
        })
      ),
    onSuccess: (e) => {
      toast.success(`Đã tạo kỳ thi ${e.code}.`)
      void qc.invalidateQueries({ queryKey: ["exams"] })
      onOpenChange(false)
      onCreated(e.id)
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Tạo kỳ thi</DialogTitle>
          <DialogDescription>
            Đáp án dùng cho hậu kiểm thông đồng; có thể nhập sau.
          </DialogDescription>
        </DialogHeader>
        <form
          id="exam-form"
          onSubmit={(e) => {
            e.preventDefault()
            m.mutate(new FormData(e.currentTarget))
          }}
        >
          <FieldGroup>
            <div className="grid grid-cols-[8rem_1fr] gap-3">
              <Field>
                <FieldLabel htmlFor="code">Mã</FieldLabel>
                <Input
                  id="code"
                  name="code"
                  required
                  maxLength={32}
                  placeholder="PY2026"
                />
              </Field>
              <Field>
                <FieldLabel htmlFor="name">Tên kỳ thi</FieldLabel>
                <Input
                  id="name"
                  name="name"
                  required
                  placeholder="Lập trình Python — cuối kỳ"
                />
              </Field>
            </div>
            <Field>
              <FieldLabel htmlFor="subject">Môn</FieldLabel>
              <Input id="subject" name="subject" />
            </Field>
            <Field>
              <FieldLabel>Hình thức</FieldLabel>
              <ToggleGroup
                value={[mode]}
                onValueChange={(v) => v[0] && setMode(v[0] as typeof mode)}
                variant="outline"
              >
                {(["HALL", "CBT", "REMOTE"] as const).map((m) => (
                  <ToggleGroupItem key={m} value={m}>
                    {MODE[m]}
                  </ToggleGroupItem>
                ))}
              </ToggleGroup>
              <FieldDescription>
                Hồ sơ chính sách mặc định chỉ bật các hành vi phù hợp với hình
                thức thi.
              </FieldDescription>
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field>
                <FieldLabel htmlFor="qc">Số câu trắc nghiệm</FieldLabel>
                <Input id="qc" name="qc" type="number" min={1} max={500} />
              </Field>
              <Field>
                <FieldLabel htmlFor="oc">Số phương án</FieldLabel>
                <Input
                  id="oc"
                  name="oc"
                  type="number"
                  min={2}
                  max={10}
                  defaultValue={4}
                />
              </Field>
            </div>
            <Field>
              <FieldLabel htmlFor="key">Đáp án</FieldLabel>
              <Input
                id="key"
                name="key"
                className="font-mono uppercase"
                placeholder="ABCDABCD…"
              />
              <FieldDescription>
                Mỗi ký tự là đáp án một câu, theo thứ tự đề gốc.
              </FieldDescription>
            </Field>
          </FieldGroup>
        </form>
        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Hủy
          </Button>
          <Button type="submit" form="exam-form" disabled={m.isPending}>
            Tạo kỳ thi
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
