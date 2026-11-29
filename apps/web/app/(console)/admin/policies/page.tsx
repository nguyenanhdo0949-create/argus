"use client"

import { PlusIcon } from "@phosphor-icons/react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import * as React from "react"
import { toast } from "sonner"

import { PageHeader, Panel } from "@/components/page-header"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import {
  Field,
  FieldDescription,
  FieldGroup,
  FieldLabel,
} from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { Switch } from "@/components/ui/switch"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import { api, errorMessage, unwrap, type Schemas } from "@/lib/api/client"
import { BEHAVIOR } from "@/lib/domain"
import { fmtDateTime } from "@/lib/format"

type Profile = Schemas["PolicyProfile"]
type Params = Schemas["BehaviorParams"]
type Mode = "HALL" | "CBT" | "REMOTE"

const GLOBAL: {
  key: keyof Profile
  label: string
  hint: string
  step: number
}[] = [
  {
    key: "base_rate",
    label: "Tỷ lệ nền π",
    hint: "Xác suất tiên nghiệm một thí sinh có hành vi bất thường.",
    step: 0.005,
  },
  {
    key: "alert_threshold",
    label: "Ngưỡng cảnh báo P_c",
    hint: "Hành vi mềm chỉ mở vụ việc khi xác suất hợp nhất vượt ngưỡng này.",
    step: 0.05,
  },
  {
    key: "max_alerts_per_5min",
    label: "Tối đa vụ việc / thí sinh / 5 phút",
    hint: "Chống bão cảnh báo: vượt mức thì gộp vào vụ việc đang mở.",
    step: 1,
  },
  {
    key: "incident_merge_gap_s",
    label: "Khoảng gộp vụ việc (giây)",
    hint: "Sự kiện cùng nhóm cách nhau ít hơn mức này được gộp.",
    step: 5,
  },
  {
    key: "absence_grace_s",
    label: "Ân hạn vắng mặt (giây)",
    hint: "Rời chỗ ngắn hơn mức này không tính là vắng.",
    step: 1,
  },
  {
    key: "face_match_threshold",
    label: "Ngưỡng so khớp khuôn mặt",
    hint: "Cosine SFace; tăng để giảm nhận nhầm, giảm để giảm từ chối nhầm.",
    step: 0.01,
  },
]

export default function PoliciesPage() {
  const qc = useQueryClient()
  const list = useQuery({
    queryKey: ["policies"],
    queryFn: () => unwrap(api.GET("/api/v1/policy-profiles")),
  })
  const [mode, setMode] = React.useState<Mode>("HALL")
  const [draft, setDraft] = React.useState<Profile | null>(null)
  const [name, setName] = React.useState("Chính sách tùy chỉnh")
  const start = useMutation({
    mutationFn: (m: Mode) =>
      unwrap(
        api.GET("/api/v1/policy-profiles/default/{mode}", {
          params: { path: { mode: m } },
        })
      ),
    onSuccess: (p) => setDraft(p as unknown as Profile),
    onError: (e) => toast.error(errorMessage(e)),
  })
  const save = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/policy-profiles", {
          body: { name, rules: { ...draft!, name } },
        })
      ),
    onSuccess: () => {
      toast.success(
        "Đã lưu hồ sơ chính sách (phiên bản mới; ca đang chạy giữ bản đã chốt)."
      )
      setDraft(null)
      void qc.invalidateQueries({ queryKey: ["policies"] })
    },
    onError: (e) => toast.error(errorMessage(e)),
  })
  const setParam = (b: string, k: keyof Params, v: number | boolean) =>
    setDraft((d) =>
      d
        ? {
            ...d,
            behaviors: { ...d.behaviors, [b]: { ...d.behaviors![b], [k]: v } },
          }
        : d
    )

  return (
    <div className="flex flex-col gap-6 p-4 lg:p-6">
      <PageHeader
        title="Hồ sơ chính sách"
        description="Mọi ngưỡng tính theo giây và được chốt vào ca thi khi bắt đầu — thay đổi về sau không ảnh hưởng ca đang chạy (tái lập được khi khiếu nại)."
        actions={
          <div className="flex items-center gap-2">
            <ToggleGroup
              value={[mode]}
              onValueChange={(v) => v[0] && setMode(v[0] as Mode)}
              variant="outline"
              aria-label="Hình thức thi"
            >
              <ToggleGroupItem value="HALL">Tại phòng</ToggleGroupItem>
              <ToggleGroupItem value="CBT">Trên máy</ToggleGroupItem>
              <ToggleGroupItem value="REMOTE">Từ xa</ToggleGroupItem>
            </ToggleGroup>
            <Button
              onClick={() => start.mutate(mode)}
              disabled={start.isPending}
            >
              <PlusIcon data-icon="inline-start" />
              Tạo từ mặc định
            </Button>
          </div>
        }
      />
      <Panel title="Các hồ sơ đã lưu">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Tên</TableHead>
              <TableHead>Hình thức</TableHead>
              <TableHead className="text-right">Phiên bản</TableHead>
              <TableHead>Tạo lúc</TableHead>
              <TableHead className="text-right">Hành vi bật</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {(list.data ?? []).map((p) => {
              const beh =
                (
                  p.rules as {
                    behaviors?: Record<string, { enabled?: boolean }>
                  }
                ).behaviors ?? {}
              return (
                <TableRow key={p.id}>
                  <TableCell className="font-medium">{p.name}</TableCell>
                  <TableCell>{p.mode}</TableCell>
                  <TableCell className="text-right tabular-nums">
                    {p.version}
                  </TableCell>
                  <TableCell className="tabular-nums">
                    {fmtDateTime(String(p.created_at))}
                  </TableCell>
                  <TableCell className="text-right tabular-nums">
                    {
                      Object.values(beh).filter((x) => x.enabled !== false)
                        .length
                    }
                  </TableCell>
                </TableRow>
              )
            })}
          </TableBody>
        </Table>
      </Panel>
      {draft && (
        <Panel
          title="Soạn hồ sơ mới"
          actions={
            <>
              <Button variant="ghost" size="sm" onClick={() => setDraft(null)}>
                Hủy
              </Button>
              <Button
                size="sm"
                disabled={save.isPending || name.trim().length < 3}
                onClick={() => save.mutate()}
              >
                Lưu hồ sơ
              </Button>
            </>
          }
        >
          <FieldGroup>
            <Field className="max-w-md">
              <FieldLabel htmlFor="pname">Tên hồ sơ</FieldLabel>
              <Input
                id="pname"
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            </Field>
            <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
              {GLOBAL.map((g) => (
                <Field key={g.key}>
                  <FieldLabel htmlFor={g.key}>{g.label}</FieldLabel>
                  <Input
                    id={g.key}
                    type="number"
                    step={g.step}
                    value={String(draft[g.key] ?? "")}
                    onChange={(e) =>
                      setDraft({ ...draft, [g.key]: Number(e.target.value) })
                    }
                  />
                  <FieldDescription>{g.hint}</FieldDescription>
                </Field>
              ))}
            </div>
          </FieldGroup>
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Hành vi</TableHead>
                <TableHead>Bật</TableHead>
                <TableHead title="Ngưỡng bật / tắt trên tín hiệu đã làm mượt (hysteresis)">
                  θ bật / tắt
                </TableHead>
                <TableHead title="Thời gian tín hiệu phải liên tục vượt/dưới ngưỡng">
                  t bật / tắt (s)
                </TableHead>
                <TableHead title="Tỷ số hợp lý log — mức đóng góp vào xác suất hợp nhất">
                  LLR
                </TableHead>
                <TableHead title="Chu kỳ bán rã của bằng chứng">
                  Bán rã (s)
                </TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {Object.entries(draft.behaviors ?? {}).map(([b, p]) => (
                <TableRow key={b}>
                  <TableCell>
                    <span className="font-mono text-xs text-muted-foreground">
                      {b.slice(0, 3)}
                    </span>{" "}
                    {BEHAVIOR[b] ?? b}
                  </TableCell>
                  <TableCell>
                    <Switch
                      checked={p.enabled !== false}
                      onCheckedChange={(v) => setParam(b, "enabled", !!v)}
                      aria-label={`Bật ${BEHAVIOR[b] ?? b}`}
                    />
                  </TableCell>
                  <TableCell>
                    <span className="flex gap-1">
                      <Input
                        aria-label="θ bật"
                        className="h-7 w-16"
                        type="number"
                        step={0.05}
                        value={p.theta_on ?? 0.6}
                        onChange={(e) =>
                          setParam(b, "theta_on", Number(e.target.value))
                        }
                      />
                      <Input
                        aria-label="θ tắt"
                        className="h-7 w-16"
                        type="number"
                        step={0.05}
                        value={p.theta_off ?? 0.4}
                        onChange={(e) =>
                          setParam(b, "theta_off", Number(e.target.value))
                        }
                      />
                    </span>
                  </TableCell>
                  <TableCell>
                    <span className="flex gap-1">
                      <Input
                        aria-label="t bật"
                        className="h-7 w-16"
                        type="number"
                        step={0.5}
                        value={p.t_on ?? 1}
                        onChange={(e) =>
                          setParam(b, "t_on", Number(e.target.value))
                        }
                      />
                      <Input
                        aria-label="t tắt"
                        className="h-7 w-16"
                        type="number"
                        step={0.5}
                        value={p.t_off ?? 2}
                        onChange={(e) =>
                          setParam(b, "t_off", Number(e.target.value))
                        }
                      />
                    </span>
                  </TableCell>
                  <TableCell>
                    <Input
                      aria-label="LLR"
                      className="h-7 w-16"
                      type="number"
                      step={0.1}
                      value={p.log_lr ?? 2}
                      onChange={(e) =>
                        setParam(b, "log_lr", Number(e.target.value))
                      }
                    />
                  </TableCell>
                  <TableCell>
                    <Input
                      aria-label="Bán rã"
                      className="h-7 w-20"
                      type="number"
                      step={60}
                      value={p.half_life_s ?? 600}
                      onChange={(e) =>
                        setParam(b, "half_life_s", Number(e.target.value))
                      }
                    />
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
          <p className="text-xs text-muted-foreground">
            <Badge variant="outline">Lưu ý</Badge> Giá trị mặc định do chuyên
            gia đặt; sẽ được hiệu chỉnh bằng dữ liệu có nhãn (giai đoạn đánh
            giá). θ tắt phải nhỏ hơn θ bật.
          </p>
        </Panel>
      )}
    </div>
  )
}
