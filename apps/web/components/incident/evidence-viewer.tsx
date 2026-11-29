"use client"

import {
  CameraIcon,
  FilmStripIcon,
  SealCheckIcon,
  SealWarningIcon,
} from "@phosphor-icons/react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import * as React from "react"
import { toast } from "sonner"

import { isSyncClip, SyncPlayback } from "@/components/incident/sync-playback"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Empty,
  EmptyDescription,
  EmptyHeader,
  EmptyTitle,
} from "@/components/ui/empty"
import { Skeleton } from "@/components/ui/skeleton"
import { Spinner } from "@/components/ui/spinner"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip"
import { api, errorMessage, unwrap, type Schemas } from "@/lib/api/client"
import { useAuth } from "@/lib/auth"
import { fmtBytes, fmtTime, shortHash } from "@/lib/format"
import { cn } from "@/lib/utils"

type Ev = Schemas["EvidenceBrief"]

/** Trình xem bằng chứng: clip/ảnh lấy qua URL ký ngắn hạn; kiểm tra toàn vẹn SHA-256 do Core tính lại. */
export function EvidenceViewer({
  items,
  incidentId,
}: {
  items: Ev[]
  incidentId: string
}) {
  const { can } = useAuth()
  const ordered = React.useMemo(
    () =>
      [...items].sort(
        (a, b) => (a.kind === "clip" ? -1 : 1) - (b.kind === "clip" ? -1 : 1)
      ),
    [items]
  )
  const [current, setCurrent] = React.useState<string | null>(
    ordered[0]?.id ?? null
  )
  const active = ordered.find((e) => e.id === current) ?? ordered[0]
  // Nhiều góc quay của cùng khoảnh khắc (Edge cắt từ đoạn ghi liên tục) ⇒ mặc định phát đồng bộ (P3.4)
  const clips = React.useMemo(() => items.filter(isSyncClip), [items])
  const angles = new Set(clips.map((c) => c.camera_id ?? c.id)).size
  const [mode, setMode] = React.useState<"sync" | "single">("sync")
  const synced = clips.length >= 2 && angles >= 2 && mode === "sync"

  if (!can("evidence.view")) {
    return (
      <p className="text-sm text-muted-foreground">
        Bạn không có quyền xem bằng chứng hình ảnh.
      </p>
    )
  }
  if (!ordered.length) {
    return (
      <Empty className="border">
        <EmptyHeader>
          <EmptyTitle>Chưa có bằng chứng</EmptyTitle>
          <EmptyDescription>
            Clip từ Edge thường đến sau sự kiện vài giây (cần đủ thời gian quay
            sau sự kiện). Giám thị có thể chụp ảnh hiện trường.
          </EmptyDescription>
        </EmptyHeader>
      </Empty>
    )
  }
  return (
    <div className="flex flex-col gap-3">
      {clips.length >= 2 && angles >= 2 && (
        <ToggleGroup
          value={[mode]}
          onValueChange={(v) => v[0] && setMode(v[0] as "sync" | "single")}
          variant="outline"
          size="sm"
          aria-label="Cách xem bằng chứng"
        >
          <ToggleGroupItem value="sync">
            Đồng bộ {angles} góc quay
          </ToggleGroupItem>
          <ToggleGroupItem value="single">Từng bằng chứng</ToggleGroupItem>
        </ToggleGroup>
      )}
      {synced && <SyncPlayback clips={clips} />}
      {!synced && active && (
        <Player key={active.id} ev={active} incidentId={incidentId} />
      )}
      {!synced && ordered.length > 1 && (
        <ul className="flex flex-wrap gap-2" aria-label="Danh sách bằng chứng">
          {ordered.map((e) => (
            <li key={e.id}>
              <Button
                variant={e.id === active?.id ? "secondary" : "outline"}
                size="sm"
                onClick={() => setCurrent(e.id)}
                aria-pressed={e.id === active?.id}
              >
                {e.kind === "clip" ? (
                  <FilmStripIcon data-icon="inline-start" />
                ) : (
                  <CameraIcon data-icon="inline-start" />
                )}
                {e.kind === "clip"
                  ? "Clip"
                  : e.source === "proctor"
                    ? "Ảnh hiện trường"
                    : "Ảnh khoảnh khắc"}
                <span className="font-mono text-xs text-muted-foreground">
                  {fmtTime(e.captured_from)}
                </span>
              </Button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function Player({ ev, incidentId }: { ev: Ev; incidentId: string }) {
  const qc = useQueryClient()
  const url = useQuery({
    queryKey: ["evidence-url", ev.id],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/evidence/{evidence_id}/url", {
          params: { path: { evidence_id: ev.id } },
        })
      ),
    staleTime: 60_000,
    enabled: ev.status === "VERIFIED" || ev.status === "SEALED",
  })
  const verify = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/evidence/{evidence_id}/verify", {
          params: { path: { evidence_id: ev.id } },
        })
      ) as Promise<{ intact: boolean }>,
    onSuccess: (r) => {
      if (r.intact)
        toast.success(
          "Toàn vẹn: SHA-256 tính lại khớp với giá trị lúc thu thập."
        )
      else toast.error("CẢNH BÁO: tệp đã bị thay đổi — SHA-256 không khớp.")
      void qc.invalidateQueries({
        queryKey: ["incidents", "detail", incidentId],
      })
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  const intact = ev.status === "VERIFIED" || ev.status === "SEALED"

  return (
    <figure className="flex flex-col gap-2">
      <div className="relative flex aspect-video items-center justify-center overflow-hidden border bg-black">
        {!intact ? (
          <p className="px-6 text-center text-sm text-muted-foreground">
            Bằng chứng ở trạng thái {ev.status} — chỉ hiển thị khi Core đã xác
            minh tệp tải lên khớp mã băm.
          </p>
        ) : url.isLoading ? (
          <Skeleton className="size-full" />
        ) : url.data ? (
          ev.mime.startsWith("video/") ? (
            <video
              src={url.data.url}
              controls
              playsInline
              preload="metadata"
              className="size-full object-contain"
            >
              <track kind="captions" />
            </video>
          ) : (
            // eslint-disable-next-line @next/next/no-img-element -- URL ký ngắn hạn từ kho S3, không qua tối ưu ảnh
            <img
              src={url.data.url}
              alt="Ảnh bằng chứng"
              className="size-full object-contain"
            />
          )
        ) : (
          <p className="text-sm text-muted-foreground">
            {url.error ? errorMessage(url.error) : "Không tải được bằng chứng"}
          </p>
        )}
      </div>
      <figcaption className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
        <Tooltip>
          <TooltipTrigger
            render={
              <span
                className={cn(
                  "flex items-center gap-1",
                  intact ? "text-ok" : "text-sev-medium"
                )}
              />
            }
          >
            {intact ? <SealCheckIcon /> : <SealWarningIcon />}
            {intact ? "Đã xác minh toàn vẹn" : "Chưa xác minh"}
          </TooltipTrigger>
          <TooltipContent>
            Core tự tính lại SHA-256 từ kho lưu trữ, không tin giá trị do Edge
            gửi.
          </TooltipContent>
        </Tooltip>
        <span className="font-mono" title={ev.sha256 ?? undefined}>
          SHA-256 {shortHash(ev.sha256, 16)}
        </span>
        <span>{fmtBytes(ev.size)}</span>
        <span className="tabular-nums">
          {fmtTime(ev.captured_from)}–{fmtTime(ev.captured_to)}
        </span>
        {ev.camera_id && (
          <span className="font-mono">cam {ev.camera_id.slice(0, 8)}</span>
        )}
        <Badge variant="outline">
          {ev.source === "edge"
            ? "Từ Edge"
            : ev.source === "proctor"
              ? "Giám thị chụp"
              : ev.source}
        </Badge>
        <Button
          variant="ghost"
          size="xs"
          className="ml-auto"
          disabled={verify.isPending}
          onClick={() => verify.mutate()}
        >
          {verify.isPending && <Spinner data-icon="inline-start" />}
          Kiểm tra lại toàn vẹn
        </Button>
      </figcaption>
    </figure>
  )
}
