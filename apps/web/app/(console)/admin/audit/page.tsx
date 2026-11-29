"use client"

import { SealCheckIcon, SealWarningIcon } from "@phosphor-icons/react"
import { useMutation, useQuery } from "@tanstack/react-query"
import * as React from "react"
import { toast } from "sonner"

import { PageHeader, Panel } from "@/components/page-header"
import { Button } from "@/components/ui/button"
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
import { api, errorMessage, unwrap } from "@/lib/api/client"
import { useAuth } from "@/lib/auth"
import { fmtDateTime, shortHash } from "@/lib/format"

type Row = {
  seq: number
  at: string
  actor_type: string
  actor_id: string | null
  action: string
  target_type: string | null
  target_id: string | null
  data: Record<string, unknown>
  ip: string | null
  hash: string
}
type Verify = {
  ok: boolean
  records: number
  last_seq: number | null
  first_bad_seq: number | null
  reason: string | null
  daily_roots: {
    day: string
    merkle_root: string
    records: number
    key_id: string
  }[]
}

export default function AuditPage() {
  const { can } = useAuth()
  const [action, setAction] = React.useState("")
  const [debounced, setDebounced] = React.useState("")
  React.useEffect(() => {
    const t = setTimeout(() => setDebounced(action.trim()), 300)
    return () => clearTimeout(t)
  }, [action])
  const rows = useQuery({
    queryKey: ["audit", debounced],
    queryFn: async () =>
      (await unwrap(
        api.GET("/api/v1/audit", {
          params: { query: { action: debounced || undefined, limit: 300 } },
        })
      )) as unknown as Row[],
  })
  const verify = useMutation({
    mutationFn: async () =>
      (await unwrap(api.GET("/api/v1/audit/verify"))) as unknown as Verify,
    onError: (e) => toast.error(errorMessage(e)),
  })
  return (
    <div className="flex flex-col gap-6 p-4 lg:p-6">
      <PageHeader
        title="Nhật ký kiểm toán"
        description="Mọi thao tác nhạy cảm được ghi nối chuỗi băm SHA-256 (không sửa, không xóa được — CSDL chặn bằng trigger); mỗi ngày ký gốc Merkle bằng Ed25519."
        actions={
          can("audit.verify") && (
            <Button onClick={() => verify.mutate()} disabled={verify.isPending}>
              {verify.isPending ? (
                <Spinner data-icon="inline-start" />
              ) : (
                <SealCheckIcon data-icon="inline-start" />
              )}
              Xác minh toàn bộ chuỗi
            </Button>
          )
        }
      />
      {verify.data && (
        <Panel title="Kết quả xác minh">
          <p
            className={
              verify.data.ok
                ? "flex items-center gap-2 text-ok"
                : "flex items-center gap-2 text-sev-critical"
            }
          >
            {verify.data.ok ? <SealCheckIcon /> : <SealWarningIcon />}
            {verify.data.ok
              ? `Nguyên vẹn: ${verify.data.records} bản ghi, chuỗi băm liên tục tới #${verify.data.last_seq}.`
              : `PHÁT HIỆN SAI LỆCH tại bản ghi #${verify.data.first_bad_seq}: ${verify.data.reason}`}
          </p>
          {verify.data.daily_roots.length > 0 && (
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Ngày</TableHead>
                  <TableHead>Gốc Merkle đã ký</TableHead>
                  <TableHead className="text-right">Bản ghi</TableHead>
                  <TableHead>Khóa</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {verify.data.daily_roots.map((r) => (
                  <TableRow key={r.day}>
                    <TableCell className="tabular-nums">{r.day}</TableCell>
                    <TableCell className="font-mono text-xs">
                      {shortHash(r.merkle_root, 32)}
                    </TableCell>
                    <TableCell className="text-right tabular-nums">
                      {r.records}
                    </TableCell>
                    <TableCell className="font-mono text-xs">
                      {r.key_id}
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          )}
        </Panel>
      )}
      <Input
        value={action}
        onChange={(e) => setAction(e.target.value)}
        placeholder="Lọc theo hành động, ví dụ incident.confirm"
        className="max-w-sm font-mono"
        aria-label="Lọc theo hành động"
      />
      <div className="border">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="w-20 text-right">#</TableHead>
              <TableHead className="w-44">Thời điểm</TableHead>
              <TableHead>Hành động</TableHead>
              <TableHead>Chủ thể</TableHead>
              <TableHead>Đối tượng</TableHead>
              <TableHead>IP</TableHead>
              <TableHead>Băm</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {(rows.data ?? []).map((r) => (
              <TableRow key={r.seq}>
                <TableCell className="text-right font-mono text-xs tabular-nums">
                  {r.seq}
                </TableCell>
                <TableCell className="tabular-nums">
                  {fmtDateTime(r.at)}
                </TableCell>
                <TableCell className="font-mono text-xs">{r.action}</TableCell>
                <TableCell className="text-xs">
                  {r.actor_type}{" "}
                  <span className="font-mono text-muted-foreground">
                    {r.actor_id?.slice(0, 8)}
                  </span>
                </TableCell>
                <TableCell className="text-xs">
                  {r.target_type ?? "—"}{" "}
                  <span className="font-mono text-muted-foreground">
                    {r.target_id?.slice(0, 8)}
                  </span>
                </TableCell>
                <TableCell className="font-mono text-xs">
                  {r.ip ?? "—"}
                </TableCell>
                <TableCell className="font-mono text-xs text-muted-foreground">
                  {shortHash(r.hash, 10)}
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </div>
    </div>
  )
}
