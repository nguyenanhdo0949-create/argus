"use client"

import { useQuery } from "@tanstack/react-query"
import { useRouter } from "next/navigation"
import * as React from "react"

import { Badge } from "@/components/ui/badge"
import {
  Empty,
  EmptyDescription,
  EmptyHeader,
  EmptyTitle,
} from "@/components/ui/empty"
import { Input } from "@/components/ui/input"
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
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
import { api, unwrap } from "@/lib/api/client"
import {
  BEHAVIOR,
  INCIDENT_STATUS,
  SEVERITY,
  severityOf,
  type Severity,
} from "@/lib/domain"
import { fmtDateTime, fmtPct } from "@/lib/format"

const ALL = "__all__"

export default function IncidentsPage() {
  const router = useRouter()
  const [scope, setScope] = React.useState<"active" | "all">("active")
  const [severity, setSeverity] = React.useState<string>(ALL)
  const [session, setSession] = React.useState<string>(ALL)
  const [text, setText] = React.useState("")
  const sessions = useQuery({
    queryKey: ["sessions", "all"],
    queryFn: () => unwrap(api.GET("/api/v1/sessions")),
  })
  const q = useQuery({
    queryKey: ["incidents", "list", scope, severity, session],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/incidents", {
          params: {
            query: {
              active_only: scope === "active",
              limit: 500,
              ...(severity !== ALL ? { severity: severity as Severity } : {}),
              ...(session !== ALL ? { session_id: session } : {}),
            },
          },
        })
      ),
  })
  const needle = text.trim().toLowerCase()
  const rows = (q.data ?? []).filter(
    (i) =>
      !needle ||
      [
        i.room_code,
        i.seat_label,
        i.candidate_code,
        i.candidate_name,
        ...i.behaviors_vi,
      ].some((v) => v?.toLowerCase().includes(needle))
  )

  return (
    <div className="flex flex-col gap-4 p-4 lg:p-6">
      <div className="flex flex-wrap items-end gap-3">
        <ToggleGroup
          value={[scope]}
          onValueChange={(v) => v[0] && setScope(v[0] as "active" | "all")}
          variant="outline"
          aria-label="Phạm vi"
        >
          <ToggleGroupItem value="active">Đang mở</ToggleGroupItem>
          <ToggleGroupItem value="all">Tất cả</ToggleGroupItem>
        </ToggleGroup>
        <Select
          items={{
            [ALL]: "Mọi mức độ",
            ...Object.fromEntries(
              Object.entries(SEVERITY).map(([k, v]) => [k, v.label])
            ),
          }}
          value={severity}
          onValueChange={(v) => setSeverity(String(v))}
        >
          <SelectTrigger className="w-44" aria-label="Mức độ">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectGroup>
              <SelectItem value={ALL}>Mọi mức độ</SelectItem>
              {(Object.keys(SEVERITY) as Severity[]).map((s) => (
                <SelectItem key={s} value={s}>
                  {SEVERITY[s].label}
                </SelectItem>
              ))}
            </SelectGroup>
          </SelectContent>
        </Select>
        <Select
          items={{
            [ALL]: "Mọi ca thi",
            ...Object.fromEntries(
              (sessions.data ?? []).map((s) => [
                s.id,
                `${s.exam_code} ${s.code} — ${s.exam_name}`,
              ])
            ),
          }}
          value={session}
          onValueChange={(v) => setSession(String(v))}
        >
          <SelectTrigger className="w-64" aria-label="Ca thi">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectGroup>
              <SelectItem value={ALL}>Mọi ca thi</SelectItem>
              {(sessions.data ?? []).map((s) => (
                <SelectItem key={s.id} value={s.id}>
                  {s.exam_code} {s.code} — {s.exam_name}
                </SelectItem>
              ))}
            </SelectGroup>
          </SelectContent>
        </Select>
        <Input
          className="w-64"
          placeholder="Lọc theo phòng, ghế, thí sinh, hành vi"
          value={text}
          onChange={(e) => setText(e.target.value)}
          aria-label="Lọc nhanh"
        />
        <span className="ml-auto text-sm text-muted-foreground tabular-nums">
          {rows.length} vụ việc
        </span>
      </div>
      <div className="border">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="w-40">Mở lúc</TableHead>
              <TableHead className="w-32">Mức độ</TableHead>
              <TableHead>Hành vi</TableHead>
              <TableHead className="w-32">Phòng / ghế</TableHead>
              <TableHead>Thí sinh</TableHead>
              <TableHead className="w-36">Trạng thái</TableHead>
              <TableHead className="w-16 text-right">P</TableHead>
              <TableHead className="w-20 text-right">Sự kiện</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {q.isLoading &&
              Array.from({ length: 6 }).map((_, i) => (
                <TableRow key={i}>
                  <TableCell colSpan={8}>
                    <Skeleton className="h-5" />
                  </TableCell>
                </TableRow>
              ))}
            {rows.map((i) => {
              const sev = severityOf(i.severity)
              return (
                <TableRow
                  key={i.id}
                  className="cursor-pointer"
                  tabIndex={0}
                  onClick={() => router.push(`/incidents/${i.id}`)}
                  onKeyDown={(e) =>
                    e.key === "Enter" && router.push(`/incidents/${i.id}`)
                  }
                >
                  <TableCell className="font-mono text-xs tabular-nums">
                    {fmtDateTime(i.opened_at)}
                  </TableCell>
                  <TableCell>
                    <Badge variant={sev.toLowerCase() as "low"}>
                      {SEVERITY[sev].label}
                    </Badge>
                  </TableCell>
                  <TableCell className="max-w-72 truncate">
                    {i.behaviors.map((b) => BEHAVIOR[b] ?? b).join(", ")}
                  </TableCell>
                  <TableCell>
                    {i.room_code}{" "}
                    <span className="text-muted-foreground">
                      {i.seat_label ?? "phòng"}
                    </span>
                  </TableCell>
                  <TableCell className="max-w-56 truncate">
                    {i.candidate_name ?? "—"}{" "}
                    {i.candidate_code && (
                      <span className="font-mono text-xs text-muted-foreground">
                        {i.candidate_code}
                      </span>
                    )}
                  </TableCell>
                  <TableCell>
                    {INCIDENT_STATUS[i.status]?.label ?? i.status}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">
                    {fmtPct(i.p_cheat)}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">
                    {i.event_count}
                  </TableCell>
                </TableRow>
              )
            })}
          </TableBody>
        </Table>
        {!q.isLoading && rows.length === 0 && (
          <Empty className="border-0 border-t">
            <EmptyHeader>
              <EmptyTitle>Không có vụ việc phù hợp</EmptyTitle>
              <EmptyDescription>
                Đổi bộ lọc hoặc chọn &quot;Tất cả&quot; để xem cả vụ việc đã
                đóng.
              </EmptyDescription>
            </EmptyHeader>
          </Empty>
        )}
      </div>
    </div>
  )
}
