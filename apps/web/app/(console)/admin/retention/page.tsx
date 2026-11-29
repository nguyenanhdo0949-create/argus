"use client"

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import * as React from "react"
import { toast } from "sonner"

import { PageHeader, Panel } from "@/components/page-header"
import { Button } from "@/components/ui/button"
import {
  Field,
  FieldDescription,
  FieldGroup,
  FieldLabel,
} from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { api, errorMessage, unwrap } from "@/lib/api/client"

const LABEL: Record<string, { label: string; hint: string }> = {
  continuous_video: {
    label: "Video ghi liên tục (tại Edge)",
    hint: "Bản ghi toàn ca, dùng khi cần đối chiếu ngoài clip sự kiện.",
  },
  dismissed_evidence: {
    label: "Bằng chứng của vụ việc đã bỏ qua",
    hint: "Không còn mục đích xử lý — xóa sớm để giảm thiểu dữ liệu.",
  },
  confirmed_evidence: {
    label: "Bằng chứng của vụ việc đã xác nhận",
    hint: "Giữ đủ thời hạn khiếu nại và thanh tra.",
  },
  biometric_template: {
    label: "Mẫu khuôn mặt",
    hint: "Hết hạn hoặc thí sinh rút đồng ý ⇒ xóa bằng hủy khóa mã hóa (crypto-shredding).",
  },
  audit_log: {
    label: "Nhật ký kiểm toán",
    hint: "Chỉ xóa theo lô ngày đã ký, không sửa từng bản ghi.",
  },
}

export default function RetentionPage() {
  const qc = useQueryClient()
  const q = useQuery({
    queryKey: ["retention"],
    queryFn: async () =>
      (await unwrap(api.GET("/api/v1/admin/retention"))) as unknown as Record<
        string,
        number
      >,
  })
  const [draft, setDraft] = React.useState<Record<string, number> | null>(null)
  const values = draft ?? q.data ?? {}
  const save = useMutation({
    mutationFn: () =>
      unwrap(
        api.PUT("/api/v1/admin/retention", { body: { policies: values } })
      ),
    onSuccess: () => {
      toast.success("Đã lưu chính sách lưu giữ. Tác vụ nền áp dụng mỗi đêm.")
      setDraft(null)
      void qc.invalidateQueries({ queryKey: ["retention"] })
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  return (
    <div className="flex flex-col gap-6 p-4 lg:p-6">
      <PageHeader
        title="Lưu giữ dữ liệu"
        description="Thời hạn lưu theo nguyên tắc tối thiểu hóa (Luật Bảo vệ dữ liệu cá nhân 2025). Tác vụ nền xóa dữ liệu quá hạn và ghi nhật ký."
      />
      <Panel title="Thời hạn (ngày)">
        <FieldGroup className="max-w-2xl">
          {Object.keys(LABEL).map((k) => (
            <Field key={k} orientation="horizontal" className="items-start">
              <div className="flex flex-1 flex-col gap-1">
                <FieldLabel htmlFor={k}>{LABEL[k].label}</FieldLabel>
                <FieldDescription>{LABEL[k].hint}</FieldDescription>
              </div>
              <Input
                id={k}
                type="number"
                min={1}
                max={3650}
                className="w-28 text-right tabular-nums"
                value={values[k] ?? ""}
                onChange={(e) =>
                  setDraft({ ...values, [k]: Number(e.target.value) })
                }
              />
            </Field>
          ))}
          <Button
            className="self-start"
            disabled={!draft || save.isPending}
            onClick={() => save.mutate()}
          >
            Lưu chính sách
          </Button>
        </FieldGroup>
      </Panel>
    </div>
  )
}
