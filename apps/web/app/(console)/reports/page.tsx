"use client"

import { FileArrowUpIcon, GraphIcon } from "@phosphor-icons/react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import * as React from "react"
import { toast } from "sonner"

import { PageHeader, Panel } from "@/components/page-header"
import {
  CollusionGraph,
  type Finding,
} from "@/components/reports/collusion-graph"
import {
  ByBehavior,
  BySeverity,
  OverTime,
} from "@/components/reports/incident-charts"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Field,
  FieldDescription,
  FieldGroup,
  FieldLabel,
} from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Spinner } from "@/components/ui/spinner"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import { api, errorMessage, postForm, unwrap } from "@/lib/api/client"
import { useAuth } from "@/lib/auth"
import { fmtDateTime } from "@/lib/format"

const ALL = "__all__"

export default function ReportsPage() {
  const { can } = useAuth()
  const exams = useQuery({
    queryKey: ["exams"],
    queryFn: () => unwrap(api.GET("/api/v1/exams")),
  })
  const [examId, setExamId] = React.useState<string>("")
  const exam = examId || exams.data?.[0]?.id || ""
  const sessions = useQuery({
    queryKey: ["sessions", "exam", exam],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/sessions", { params: { query: { exam_id: exam } } })
      ),
    enabled: !!exam,
  })
  const [sessionId, setSessionId] = React.useState<string>(ALL)
  const incidents = useQuery({
    queryKey: ["incidents", "report", exam, sessionId],
    queryFn: async () => {
      const ids =
        sessionId === ALL ? (sessions.data ?? []).map((s) => s.id) : [sessionId]
      const parts = await Promise.all(
        ids.map((id) =>
          unwrap(
            api.GET("/api/v1/incidents", {
              params: { query: { session_id: id, limit: 500 } },
            })
          )
        )
      )
      return parts.flat()
    },
    enabled: !!sessions.data && can("incident.read"),
  })
  const session = sessions.data?.find((s) => s.id === sessionId)
  const [view, setView] = React.useState<"chart" | "table">("chart")

  return (
    <div className="flex flex-col gap-6 p-4 lg:p-6">
      <PageHeader
        title="Báo cáo và hậu kiểm"
        description="Thống kê vụ việc theo kỳ thi/ca thi và phân tích thông đồng từ bài làm sau thi (chỉ là căn cứ để xem xét, không phải kết luận)."
      />
      <div
        className="flex flex-wrap items-center gap-3"
        role="group"
        aria-label="Bộ lọc báo cáo"
      >
        <Select
          items={Object.fromEntries(
            (exams.data ?? []).map((e) => [e.id, `${e.code} — ${e.name}`])
          )}
          value={exam}
          onValueChange={(v) => {
            setExamId(String(v))
            setSessionId(ALL)
          }}
        >
          <SelectTrigger className="w-72" aria-label="Kỳ thi">
            <SelectValue placeholder="Chọn kỳ thi" />
          </SelectTrigger>
          <SelectContent>
            <SelectGroup>
              {(exams.data ?? []).map((e) => (
                <SelectItem key={e.id} value={e.id}>
                  {e.code} — {e.name}
                </SelectItem>
              ))}
            </SelectGroup>
          </SelectContent>
        </Select>
        <Select
          items={{
            [ALL]: "Mọi ca của kỳ thi",
            ...Object.fromEntries(
              (sessions.data ?? []).map((s) => [
                s.id,
                `Ca ${s.code} (${fmtDateTime(s.starts_at)})`,
              ])
            ),
          }}
          value={sessionId}
          onValueChange={(v) => setSessionId(String(v))}
        >
          <SelectTrigger className="w-56" aria-label="Ca thi">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectGroup>
              <SelectItem value={ALL}>Mọi ca của kỳ thi</SelectItem>
              {(sessions.data ?? []).map((s) => (
                <SelectItem key={s.id} value={s.id}>
                  Ca {s.code} ({fmtDateTime(s.starts_at)})
                </SelectItem>
              ))}
            </SelectGroup>
          </SelectContent>
        </Select>
        <ToggleGroup
          value={[view]}
          onValueChange={(v) => v[0] && setView(v[0] as "chart" | "table")}
          variant="outline"
          className="ml-auto"
          aria-label="Kiểu hiển thị"
        >
          <ToggleGroupItem value="chart">Biểu đồ</ToggleGroupItem>
          <ToggleGroupItem value="table">Bảng số liệu</ToggleGroupItem>
        </ToggleGroup>
      </div>

      {view === "chart" ? (
        <div className="grid gap-6 xl:grid-cols-2">
          <Panel
            title={`Vụ việc theo hành vi (${incidents.data?.length ?? 0})`}
          >
            <ByBehavior incidents={incidents.data ?? []} />
          </Panel>
          <div className="flex flex-col gap-6">
            <Panel title="Theo mức độ">
              <BySeverity incidents={incidents.data ?? []} />
            </Panel>
            {session && (
              <Panel title="Theo thời gian trong ca (phút kể từ giờ bắt đầu)">
                <OverTime
                  incidents={incidents.data ?? []}
                  startsAt={session.starts_at}
                  endsAt={session.ends_at}
                />
              </Panel>
            )}
          </div>
        </div>
      ) : (
        <Panel title="Bảng số liệu vụ việc">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Mở lúc</TableHead>
                <TableHead>Hành vi</TableHead>
                <TableHead>Mức độ</TableHead>
                <TableHead>Phòng/ghế</TableHead>
                <TableHead>Trạng thái</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {(incidents.data ?? []).map((i) => (
                <TableRow key={i.id}>
                  <TableCell className="tabular-nums">
                    {fmtDateTime(i.opened_at)}
                  </TableCell>
                  <TableCell>{i.behaviors_vi.join(", ")}</TableCell>
                  <TableCell>{i.severity}</TableCell>
                  <TableCell>
                    {i.room_code} {i.seat_label ?? "phòng"}
                  </TableCell>
                  <TableCell>{i.status}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Panel>
      )}

      {exam && <CollusionPanel examId={exam} />}
    </div>
  )
}

function CollusionPanel({ examId }: { examId: string }) {
  const { can } = useAuth()
  const qc = useQueryClient()
  const latest = useQuery({
    queryKey: ["collusion", examId],
    queryFn: async () =>
      (await unwrap(
        api.GET("/api/v1/exams/{exam_id}/collusion/latest", {
          params: { path: { exam_id: examId } },
        })
      )) as unknown as {
        run_id: string
        created_at: string
        summary: Record<string, unknown>
        findings: Finding[]
      } | null,
    retry: false,
  })
  const [scope, setScope] = React.useState("neighbors")
  const [alpha, setAlpha] = React.useState(0.01)
  const fileRef = React.useRef<HTMLInputElement>(null)
  const imp = useMutation({
    mutationFn: (file: File) => {
      const f = new FormData()
      f.append("file", file)
      return postForm<{ imported?: number; rows?: number }>(
        `/api/v1/exams/${examId}/responses/import`,
        f
      )
    },
    onSuccess: (r) =>
      toast.success(`Đã nhập bài làm (${r.imported ?? r.rows ?? "?"} dòng).`),
    onError: (e) => toast.error(errorMessage(e)),
  })
  const run = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/exams/{exam_id}/collusion", {
          params: { path: { exam_id: examId } },
          body: {
            alpha,
            min_wrong_matches: 3,
            scope,
            neighbor_distance_m: 1.6,
          },
        })
      ),
    onSuccess: () => {
      toast.success("Đã chạy phân tích thông đồng.")
      void qc.invalidateQueries({ queryKey: ["collusion", examId] })
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  const findings = (latest.data?.findings ?? [])
    .filter((f) => f.flagged)
    .sort((a, b) => a.q_value - b.q_value)
  return (
    <Panel
      title="Phân tích thông đồng (ω-index, hiệu chỉnh FDR Benjamini–Hochberg)"
      actions={
        can("analytics.run") && (
          <>
            <input
              ref={fileRef}
              type="file"
              accept=".csv,.xlsx"
              className="sr-only"
              tabIndex={-1}
              aria-label="Chọn tệp bài làm (CSV hoặc XLSX)"
              onChange={(e) => {
                const f = e.target.files?.[0]
                if (f) imp.mutate(f)
                e.target.value = ""
              }}
            />
            <Button
              size="sm"
              variant="outline"
              disabled={imp.isPending}
              onClick={() => fileRef.current?.click()}
            >
              <FileArrowUpIcon data-icon="inline-start" />
              Nhập bài làm
            </Button>
          </>
        )
      }
    >
      <p className="text-sm text-muted-foreground">
        So sánh từng cặp thí sinh: số câu trả lời trùng (đặc biệt câu SAI giống
        nhau) so với kỳ vọng theo năng lực, ước lượng bằng IRT phi tham số. Ưu
        tiên cặp ngồi cạnh nhau để giảm báo giả.
      </p>
      {can("analytics.run") && (
        <FieldGroup className="flex-row flex-wrap items-end gap-3">
          <Field className="w-56">
            <FieldLabel htmlFor="collusion-scope">Phạm vi so sánh</FieldLabel>
            <Select
              items={{
                neighbors: "Ngồi cạnh nhau (≤ 1,6 m)",
                same_room: "Cùng phòng",
                all: "Mọi cặp trong kỳ thi",
              }}
              value={scope}
              onValueChange={(v) => setScope(String(v))}
            >
              <SelectTrigger id="collusion-scope" aria-label="Phạm vi so sánh">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectGroup>
                  <SelectItem value="neighbors">
                    Ngồi cạnh nhau (≤ 1,6 m)
                  </SelectItem>
                  <SelectItem value="same_room">Cùng phòng</SelectItem>
                  <SelectItem value="all">Mọi cặp trong kỳ thi</SelectItem>
                </SelectGroup>
              </SelectContent>
            </Select>
          </Field>
          <Field className="w-32">
            <FieldLabel htmlFor="alpha">Mức FDR (α)</FieldLabel>
            <Input
              id="alpha"
              type="number"
              step="0.005"
              min={0.001}
              max={0.2}
              value={alpha}
              onChange={(e) => setAlpha(Number(e.target.value))}
            />
          </Field>
          <Button disabled={run.isPending} onClick={() => run.mutate()}>
            {run.isPending ? (
              <Spinner data-icon="inline-start" />
            ) : (
              <GraphIcon data-icon="inline-start" />
            )}
            Chạy phân tích
          </Button>
          <FieldDescription className="w-full">
            Cần nhập bài làm (mã thí sinh, mã đề, đáp án từng câu) trước khi
            chạy.
          </FieldDescription>
        </FieldGroup>
      )}
      {latest.data ? (
        <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
          <CollusionGraph findings={latest.data.findings} />
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Cặp thí sinh</TableHead>
                <TableHead className="text-right">Sai giống nhau</TableHead>
                <TableHead className="text-right">ω</TableHead>
                <TableHead className="text-right">q-value</TableHead>
                <TableHead className="text-right">Khoảng cách</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {findings.map((f) => (
                <TableRow key={`${f.a}-${f.b}`}>
                  <TableCell className="font-mono text-xs">
                    {f.a_code} ↔ {f.b_code}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">
                    {f.wrong_matches}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">
                    {f.omega.toFixed(2)}
                  </TableCell>
                  <TableCell className="text-right font-mono text-xs tabular-nums">
                    {f.q_value.toExponential(1)}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">
                    {f.seat_distance_m != null
                      ? `${f.seat_distance_m.toFixed(1)} m`
                      : "—"}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <p className="text-xs text-muted-foreground xl:col-span-2">
            Lần chạy {fmtDateTime(latest.data.created_at)}.{" "}
            <Badge variant="outline">{findings.length} cặp vượt ngưỡng</Badge>{" "}
            Kết quả là chỉ báo thống kê; hội đồng cần đối chiếu bằng chứng khác
            trước khi kết luận.
          </p>
        </div>
      ) : (
        <p className="text-sm text-muted-foreground">
          Chưa có lần phân tích nào cho kỳ thi này.
        </p>
      )}
    </Panel>
  )
}
