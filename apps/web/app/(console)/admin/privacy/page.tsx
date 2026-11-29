"use client"

import {
  DownloadSimpleIcon,
  MagnifyingGlassIcon,
  TrashIcon,
} from "@phosphor-icons/react"
import { useMutation } from "@tanstack/react-query"
import * as React from "react"
import { toast } from "sonner"

import { PageHeader, Panel } from "@/components/page-header"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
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
  Field,
  FieldDescription,
  FieldGroup,
  FieldLabel,
} from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { Spinner } from "@/components/ui/spinner"
import { Textarea } from "@/components/ui/textarea"
import { api, downloadFile, errorMessage, unwrap } from "@/lib/api/client"
import type { components } from "@/lib/api/schema"

type Subject = components["schemas"]["SubjectOut"]
type Erased = components["schemas"]["EraseOut"]

const CONSENT_LABEL: Record<string, string> = {
  BIOMETRIC_VERIFICATION: "Sinh trắc khuôn mặt",
  VIDEO_MONITORING: "Ghi hình phòng thi",
  AUDIO_MONITORING: "Phân tích âm thanh",
}

export default function PrivacyRequestsPage() {
  const [code, setCode] = React.useState("")
  const [subjects, setSubjects] = React.useState<Subject[] | null>(null)
  const [erasing, setErasing] = React.useState<Subject | null>(null)
  const [busy, setBusy] = React.useState<string | null>(null)

  const lookup = useMutation({
    mutationFn: async () =>
      (await unwrap(
        api.GET("/api/v1/privacy/subjects", {
          params: { query: { code: code.trim() } },
        })
      )) as Subject[],
    onSuccess: (rows) => setSubjects(rows),
    onError: (e) => toast.error(errorMessage(e)),
  })

  return (
    <div className="flex flex-col gap-6 p-4 lg:p-6">
      <PageHeader
        title="Quyền chủ thể dữ liệu"
        description="Xử lý yêu cầu xem/nhận bản sao và xóa dữ liệu của thí sinh theo Luật Bảo vệ dữ liệu cá nhân. Mọi thao tác được ghi nhật ký kiểm toán."
      />
      <Panel title="Tìm chủ thể">
        <form
          className="flex max-w-xl items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault()
            if (code.trim().length >= 2) lookup.mutate()
          }}
        >
          <Field className="flex-1">
            <FieldLabel htmlFor="dsr-code">Mã thí sinh</FieldLabel>
            <Input
              id="dsr-code"
              value={code}
              onChange={(e) => setCode(e.target.value)}
              placeholder="Mã do người yêu cầu cung cấp sau khi đã xác minh danh tính"
              autoComplete="off"
            />
          </Field>
          <Button
            type="submit"
            disabled={code.trim().length < 2 || lookup.isPending}
          >
            {lookup.isPending ? (
              <Spinner data-icon="inline-start" />
            ) : (
              <MagnifyingGlassIcon data-icon="inline-start" />
            )}
            Tìm
          </Button>
        </form>
        {subjects?.length === 0 && (
          <p className="text-sm text-muted-foreground">
            Không có thí sinh mang mã này.
          </p>
        )}
        {subjects?.map((s) => (
          <div key={s.id} className="flex flex-col gap-3 rounded-md border p-4">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono text-sm">{s.code}</span>
              {!s.is_active && <Badge variant="secondary">Đã vô hiệu</Badge>}
              {s.has_biometric_template && (
                <Badge variant="outline">Có mẫu khuôn mặt</Badge>
              )}
              {s.open_incidents > 0 && (
                <Badge variant="destructive">
                  {s.open_incidents} vụ việc chưa kết thúc
                </Badge>
              )}
            </div>
            <p className="text-sm text-muted-foreground">
              Đồng ý còn hiệu lực:{" "}
              {s.active_consents.length
                ? s.active_consents.map((c) => CONSENT_LABEL[c] ?? c).join(", ")
                : "không có"}
            </p>
            <div className="flex flex-wrap gap-2">
              <Button
                variant="outline"
                disabled={busy !== null}
                onClick={async () => {
                  setBusy(s.id)
                  try {
                    await downloadFile(
                      `/api/v1/candidates/${s.id}/data-export`,
                      `du-lieu-thi-sinh-${s.code}.json`
                    )
                    toast.success(
                      "Đã tạo bản sao dữ liệu. Gửi cho người yêu cầu qua kênh an toàn."
                    )
                  } catch (e) {
                    toast.error(errorMessage(e))
                  } finally {
                    setBusy(null)
                  }
                }}
              >
                {busy === s.id ? (
                  <Spinner data-icon="inline-start" />
                ) : (
                  <DownloadSimpleIcon data-icon="inline-start" />
                )}
                Xuất dữ liệu (JSON)
              </Button>
              <Button
                variant="destructive"
                disabled={!s.is_active}
                onClick={() => setErasing(s)}
              >
                <TrashIcon data-icon="inline-start" />
                Xóa theo yêu cầu…
              </Button>
            </div>
          </div>
        ))}
      </Panel>
      <EraseDialog
        subject={erasing}
        onClose={() => setErasing(null)}
        onDone={() => {
          setErasing(null)
          lookup.mutate()
        }}
      />
    </div>
  )
}

function EraseDialog({
  subject,
  onClose,
  onDone,
}: {
  subject: Subject | null
  onClose: () => void
  onDone: () => void
}) {
  const [ref, setRef] = React.useState("")
  const [reason, setReason] = React.useState("")
  const [result, setResult] = React.useState<Erased | null>(null)
  const erase = useMutation({
    mutationFn: async () =>
      (await unwrap(
        api.POST("/api/v1/candidates/{candidate_id}/erase", {
          params: { path: { candidate_id: subject?.id ?? "" } },
          body: { request_ref: ref.trim(), reason: reason.trim() },
        })
      )) as Erased,
    onSuccess: (r) => setResult(r),
    onError: (e) => toast.error(errorMessage(e)),
  })
  const close = () => {
    const done = result !== null
    setRef("")
    setReason("")
    setResult(null)
    if (done) onDone()
    else onClose()
  }
  return (
    <Dialog open={subject !== null} onOpenChange={(o) => !o && close()}>
      <DialogContent className="sm:max-w-lg">
        <DialogHeader>
          <DialogTitle>Xóa dữ liệu thí sinh {subject?.code}</DialogTitle>
          <DialogDescription>
            Xóa mẫu sinh trắc, thông tin điều chỉnh, telemetry, tổng hợp hành
            vi; ẩn danh hồ sơ. Kết quả thi và vụ việc đã kết luận được giữ ở
            dạng ẩn danh theo quy chế. Không hoàn tác được.
          </DialogDescription>
        </DialogHeader>
        {result ? (
          <Alert>
            <AlertTitle>Đã xóa và cấp chứng nhận</AlertTitle>
            <AlertDescription>
              Số chứng nhận xóa:{" "}
              <span className="font-mono">{result.certificate_id}</span>. Gửi số
              này cho người yêu cầu. Đã xóa{" "}
              {Object.values(result.erased).reduce((a, b) => a + b, 0)} mục.
            </AlertDescription>
          </Alert>
        ) : (
          <FieldGroup>
            {subject && subject.open_incidents > 0 && (
              <Alert variant="destructive">
                <AlertTitle>Đang giữ pháp lý</AlertTitle>
                <AlertDescription>
                  Thí sinh còn {subject.open_incidents} vụ việc chưa kết thúc —
                  hệ thống sẽ tạm hoãn xóa để bảo vệ quyền khiếu nại.
                </AlertDescription>
              </Alert>
            )}
            <Field>
              <FieldLabel htmlFor="dsr-ref">Số hồ sơ yêu cầu</FieldLabel>
              <Input
                id="dsr-ref"
                value={ref}
                onChange={(e) => setRef(e.target.value)}
                placeholder="DSR-2026-001"
              />
            </Field>
            <Field>
              <FieldLabel htmlFor="dsr-reason">Căn cứ / ghi chú</FieldLabel>
              <Textarea
                id="dsr-reason"
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                rows={3}
              />
              <FieldDescription>
                Ghi vào chứng nhận xóa và nhật ký kiểm toán.
              </FieldDescription>
            </Field>
          </FieldGroup>
        )}
        <DialogFooter>
          {result ? (
            <Button onClick={close}>Đóng</Button>
          ) : (
            <>
              <Button variant="outline" onClick={close}>
                Hủy
              </Button>
              <Button
                variant="destructive"
                disabled={
                  ref.trim().length < 2 ||
                  reason.trim().length < 5 ||
                  erase.isPending
                }
                onClick={() => erase.mutate()}
              >
                {erase.isPending ? (
                  <Spinner data-icon="inline-start" />
                ) : (
                  <TrashIcon data-icon="inline-start" />
                )}
                Xóa vĩnh viễn
              </Button>
            </>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
