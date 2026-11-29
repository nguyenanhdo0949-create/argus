"use client"

import {
  ArrowUpRightIcon,
  DoorOpenIcon,
  UserCheckIcon,
} from "@phosphor-icons/react"
import { useMutation } from "@tanstack/react-query"
import Link from "next/link"
import { toast } from "sonner"

import { LinkButton } from "@/components/link-button"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Separator } from "@/components/ui/separator"
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetFooter,
  SheetHeader,
  SheetTitle,
} from "@/components/ui/sheet"
import { api, errorMessage, unwrap } from "@/lib/api/client"
import { useAuth } from "@/lib/auth"
import { BEHAVIOR, INCIDENT_STATUS, SEVERITY, severityOf } from "@/lib/domain"
import { fmtPct, fmtTime } from "@/lib/format"

import type { SeatState } from "./seat-map"

const SEAT_STATUS: Record<string, string> = {
  ASSIGNED: "Chưa điểm danh",
  CHECKED_IN: "Đã điểm danh",
  ABSENT: "Vắng thi",
  CANCELLED: "Đã hủy xếp chỗ",
}

export function SeatDetail({
  state,
  sessionId,
  roomId,
  onOpenChange,
}: {
  state: SeatState | null
  sessionId: string
  roomId: string | null
  onOpenChange: (open: boolean) => void
}) {
  const { can } = useAuth()
  const seat = state?.seat
  const start = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST(
          "/api/v1/seat-assignments/{seat_assignment_id}/absence/start",
          {
            params: { path: { seat_assignment_id: seat!.seat_assignment_id } },
            body: { notes: "Ra ngoài có phép (ghi nhận từ Console)" },
          }
        )
      ),
    onSuccess: () =>
      toast.success(
        `Đã ghi nhận ${seat?.candidate_name} ra ngoài có phép. Edge sẽ không cảnh báo vắng mặt.`
      ),
    onError: (e) => toast.error(errorMessage(e)),
  })
  const end = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/seat-assignments/{seat_assignment_id}/absence/end", {
          params: { path: { seat_assignment_id: seat!.seat_assignment_id } },
        })
      ),
    onSuccess: () =>
      toast.success(
        "Đã ghi nhận quay lại. Hệ thống sẽ xác thực lại khuôn mặt tại chỗ ngồi."
      ),
    onError: (e) => toast.error(errorMessage(e)),
  })

  return (
    <Sheet open={!!state} onOpenChange={onOpenChange}>
      <SheetContent className="flex w-full flex-col gap-0 sm:max-w-md">
        {seat && state && (
          <>
            <SheetHeader className="border-b">
              <SheetTitle className="flex items-baseline gap-2">
                Ghế <span className="font-mono">{seat.label}</span>
              </SheetTitle>
              <SheetDescription>
                {seat.candidate_name}{" "}
                <span className="font-mono">{seat.candidate_code}</span>
              </SheetDescription>
            </SheetHeader>
            <dl className="grid grid-cols-2 gap-x-4 gap-y-3 p-4 text-sm">
              <dt className="text-muted-foreground">Trạng thái</dt>
              <dd>{SEAT_STATUS[seat.status] ?? seat.status}</dd>
              <dt className="text-muted-foreground">Lớp</dt>
              <dd>{seat.class_group ?? "—"}</dd>
              <dt className="text-muted-foreground">Mã đề</dt>
              <dd className="font-mono">{seat.variant ?? "—"}</dd>
              <dt className="text-muted-foreground">Xác suất hợp nhất</dt>
              <dd className="tabular-nums">
                {state.incidents.length ? fmtPct(state.p) : "—"}
              </dd>
            </dl>
            <Separator />
            <div className="flex min-h-0 flex-1 flex-col gap-2 overflow-auto p-4">
              <h3 className="text-sm font-semibold">
                Vụ việc đang mở ({state.incidents.length})
              </h3>
              {state.incidents.length === 0 && (
                <p className="text-sm text-muted-foreground">
                  Không có vụ việc nào đang mở cho ghế này.
                </p>
              )}
              <ul className="flex flex-col gap-2">
                {state.incidents.map((i) => {
                  const sev = severityOf(i.severity)
                  return (
                    <li key={i.id}>
                      <Link
                        href={`/incidents/${i.id}`}
                        className="flex flex-col gap-1 border p-3 hover:bg-accent"
                      >
                        <span className="flex items-center gap-2">
                          <Badge variant={sev.toLowerCase() as "low"}>
                            {SEVERITY[sev].label}
                          </Badge>
                          <span className="text-sm font-medium">
                            {i.behaviors
                              .map((b) => BEHAVIOR[b] ?? b)
                              .join(", ")}
                          </span>
                        </span>
                        <span className="flex gap-3 text-xs text-muted-foreground">
                          <span>{INCIDENT_STATUS[i.status]?.label}</span>
                          <span className="tabular-nums">
                            mở lúc {fmtTime(i.opened_at)}
                          </span>
                          <span className="tabular-nums">
                            P {fmtPct(i.p_cheat)}
                          </span>
                        </span>
                      </Link>
                    </li>
                  )
                })}
              </ul>
            </div>
            <SheetFooter className="border-t">
              {can("alert.handle") && seat.status === "CHECKED_IN" && (
                <div className="grid grid-cols-2 gap-2">
                  <Button
                    variant="outline"
                    disabled={start.isPending}
                    onClick={() => start.mutate()}
                  >
                    <DoorOpenIcon data-icon="inline-start" />
                    Cho ra ngoài
                  </Button>
                  <Button
                    variant="outline"
                    disabled={end.isPending}
                    onClick={() => end.mutate()}
                  >
                    <UserCheckIcon data-icon="inline-start" />
                    Đã quay lại
                  </Button>
                </div>
              )}
              {roomId && (
                <LinkButton
                  href={`/live/${sessionId}/${roomId}?seat=${seat.seat_id}`}
                >
                  <ArrowUpRightIcon data-icon="inline-start" />
                  Mở phòng thi trực tiếp
                </LinkButton>
              )}
            </SheetFooter>
          </>
        )}
      </SheetContent>
    </Sheet>
  )
}
