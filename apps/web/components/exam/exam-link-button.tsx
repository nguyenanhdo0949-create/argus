"use client"

/**
 * Cấp đường dẫn vào ứng dụng thi cho một thí sinh ĐÃ điểm danh (CBT/Remote).
 * Token phiên thi nằm sau dấu "#" ⇒ không đi vào nhật ký máy chủ hay lịch sử trình duyệt của máy thi.
 */
import { CopySimpleIcon, LinkSimpleIcon } from "@phosphor-icons/react"
import { useMutation } from "@tanstack/react-query"
import QRCode from "qrcode"
import * as React from "react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Spinner } from "@/components/ui/spinner"
import { api, errorMessage, unwrap } from "@/lib/api/client"
import { fmtTime } from "@/lib/format"

export function ExamLinkButton({
  sessionId,
  seatAssignmentId,
  candidate,
}: {
  sessionId: string
  seatAssignmentId: string
  candidate: string
}) {
  const [open, setOpen] = React.useState(false)
  const [link, setLink] = React.useState<{
    url: string
    qr: string
    until: number
  } | null>(null)
  const issue = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/sessions/{session_id}/candidate-token", {
          params: { path: { session_id: sessionId } },
          body: { seat_assignment_id: seatAssignmentId },
        })
      ),
    onSuccess: async (r) => {
      const url = `${window.location.origin}/exam#t=${String(r.token)}`
      setLink({
        url,
        qr: await QRCode.toDataURL(url, {
          margin: 1,
          width: 256,
          errorCorrectionLevel: "L",
        }),
        until: Date.now() + Number(r.expires_in) * 1000,
      })
    },
    onError: (e) => {
      toast.error(errorMessage(e))
      setOpen(false)
    },
  })
  return (
    <>
      <Button
        size="sm"
        variant="outline"
        onClick={() => {
          setOpen(true)
          issue.mutate()
        }}
      >
        <LinkSimpleIcon data-icon="inline-start" />
        Vào thi
      </Button>
      <Dialog
        open={open}
        onOpenChange={(o) => {
          setOpen(o)
          if (!o) setLink(null)
        }}
      >
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Đường dẫn vào bài thi — {candidate}</DialogTitle>
            <DialogDescription>
              Mở trên máy thi của chính thí sinh này: quét mã QR hoặc dán đường
              dẫn. Không gửi qua nhóm chat hay kênh công khai.
            </DialogDescription>
          </DialogHeader>
          {issue.isPending || !link ? (
            <div className="flex justify-center py-10">
              <Spinner />
            </div>
          ) : (
            <div className="flex flex-col items-center gap-4">
              {/* eslint-disable-next-line @next/next/no-img-element -- QR sinh cục bộ dạng data URL */}
              <img
                src={link.qr}
                alt="Mã QR đường dẫn vào bài thi"
                className="size-64 border bg-white p-1"
              />
              <Input
                readOnly
                value={link.url}
                aria-label="Đường dẫn vào bài thi"
                onFocus={(e) => e.currentTarget.select()}
                className="font-mono text-xs"
              />
              <p className="text-sm text-muted-foreground">
                Hiệu lực đến {fmtTime(link.until)} (hết ca thi + 30 phút). Cấp
                lại sẽ tạo đường dẫn mới; đường dẫn cũ vẫn dùng được đến khi hết
                hạn.
              </p>
            </div>
          )}
          <DialogFooter>
            <Button
              variant="outline"
              disabled={!link}
              onClick={async () => {
                if (!link) return
                await navigator.clipboard.writeText(link.url)
                toast.success("Đã sao chép đường dẫn.")
              }}
            >
              <CopySimpleIcon data-icon="inline-start" />
              Sao chép
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  )
}
