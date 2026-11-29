"use client"

/**
 * Thư viện giao diện (P3.1 — thay Storybook, ADR-0023): token và mọi thành phần dùng chung của Console ở mọi biến thể
 * và trạng thái, dựng bằng CHÍNH các thành phần thật (không bản sao riêng cho tài liệu).
 * e2e/design.spec.ts chụp ảnh chuẩn ở chế độ tối + sáng và chạy axe (WCAG 2.1 AA) ⇒ đổi token/biến thể là thấy ngay.
 */
import {
  CheckCircleIcon,
  MagnifyingGlassIcon,
  WarningIcon,
} from "@phosphor-icons/react"
import { useTheme } from "next-themes"
import * as React from "react"

import { PageHeader, Panel } from "@/components/page-header"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import {
  Empty,
  EmptyDescription,
  EmptyHeader,
  EmptyTitle,
} from "@/components/ui/empty"
import {
  Field,
  FieldDescription,
  FieldError,
  FieldGroup,
  FieldLabel,
} from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { Kbd } from "@/components/ui/kbd"
import { Progress } from "@/components/ui/progress"
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group"
import {
  Select,
  SelectContent,
  SelectGroup,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select"
import { Skeleton } from "@/components/ui/skeleton"
import { Spinner } from "@/components/ui/spinner"
import { Switch } from "@/components/ui/switch"
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { Textarea } from "@/components/ui/textarea"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"

const COLORS: { token: string; use: string }[] = [
  { token: "background", use: "Nền trang" },
  { token: "card", use: "Bảng, thẻ" },
  { token: "muted", use: "Nền phụ" },
  { token: "foreground", use: "Chữ chính" },
  { token: "muted-foreground", use: "Chữ phụ" },
  { token: "border", use: "Viền, đường kẻ" },
  { token: "primary", use: "Thao tác chính (tím mực tím)" },
  { token: "secondary", use: "Thao tác phụ" },
  { token: "accent", use: "Nhấn mạnh nhẹ" },
  { token: "ring", use: "Vòng tiêu điểm" },
  { token: "destructive", use: "Thao tác phá hủy" },
  { token: "ok", use: "Bình thường, đạt" },
  { token: "info", use: "Thông tin" },
  { token: "sev-low", use: "Mức Thấp" },
  { token: "sev-medium", use: "Mức Trung bình" },
  { token: "sev-high", use: "Mức Cao" },
  { token: "sev-critical", use: "Mức Nghiêm trọng (đỏ con dấu)" },
  { token: "chart-1", use: "Biểu đồ 1" },
  { token: "chart-2", use: "Biểu đồ 2" },
  { token: "chart-3", use: "Biểu đồ 3" },
  { token: "chart-4", use: "Biểu đồ 4" },
  { token: "chart-5", use: "Biểu đồ 5" },
]

const BUTTON_VARIANTS = [
  "default",
  "secondary",
  "outline",
  "ghost",
  "destructive",
  "link",
] as const
const BUTTON_SIZES = ["xs", "sm", "default", "lg"] as const
const BADGES = [
  ["default", "Mặc định"],
  ["secondary", "Phụ"],
  ["outline", "Viền"],
  ["ok", "Đã xác minh"],
  ["info", "Thông tin"],
  ["low", "Thấp"],
  ["medium", "Trung bình"],
  ["high", "Cao"],
  ["critical", "Nghiêm trọng"],
  ["destructive", "Lỗi"],
] as const

export default function DesignSystemPage() {
  const { resolvedTheme, setTheme } = useTheme()
  const [mode, setMode] = React.useState("HALL")
  const [room, setRoom] = React.useState("A101")
  return (
    <div className="flex flex-col gap-6 p-4 lg:p-6">
      <PageHeader
        title="Thư viện giao diện"
        description="Token và thành phần dùng chung của Console — tài liệu sống, tự kiểm hồi quy hình ảnh và trợ năng (thay Storybook)."
        actions={
          <Button
            variant="outline"
            onClick={() =>
              setTheme(resolvedTheme === "light" ? "dark" : "light")
            }
          >
            Xem chế độ {resolvedTheme === "light" ? "tối" : "sáng"}
          </Button>
        }
      />

      <Panel title="Màu ngữ nghĩa">
        <ul className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-6">
          {COLORS.map((c) => (
            <li key={c.token} className="flex flex-col gap-1.5">
              <span
                className="h-12 border"
                style={{ background: `var(--${c.token})` }}
                aria-hidden
              />
              <span className="font-mono text-xs">--{c.token}</span>
              <span className="text-xs text-muted-foreground">{c.use}</span>
            </li>
          ))}
        </ul>
      </Panel>

      <div className="grid gap-6 xl:grid-cols-2">
        <Panel title="Chữ">
          <div className="flex flex-col gap-3">
            <p className="font-heading text-2xl font-semibold tracking-tight">
              Tiêu đề trang — Be Vietnam Pro 24
            </p>
            <p className="font-heading text-lg font-semibold">
              Tiêu đề mục — 18, đậm
            </p>
            <p className="text-sm">
              Nội dung 14: Thí sinh rời phòng không xin phép 41 giây; giám thị
              đã ghi nhận và lập biên bản theo quy chế.
            </p>
            <p className="text-xs text-muted-foreground">
              Chú thích 12, chữ phụ — vẫn đạt tương phản AA trên nền.
            </p>
            <p className="font-mono text-sm tabular-nums">
              JetBrains Mono · SHA-256 3f9a…c21e · 14:03:21,4 · 1.234.567
            </p>
          </div>
        </Panel>

        <Panel title="Huy hiệu">
          <div className="flex flex-wrap gap-2">
            {BADGES.map(([v, label]) => (
              <Badge key={v} variant={v}>
                {label}
              </Badge>
            ))}
          </div>
        </Panel>
      </div>

      <Panel title="Nút">
        <div className="flex flex-col gap-4">
          {BUTTON_VARIANTS.map((v) => (
            <div key={v} className="flex flex-wrap items-center gap-2">
              <span className="w-24 font-mono text-xs text-muted-foreground">
                {v}
              </span>
              {BUTTON_SIZES.map((s) => (
                <Button key={s} variant={v} size={s}>
                  Nút {s}
                </Button>
              ))}
              <Button variant={v} disabled>
                Vô hiệu
              </Button>
            </div>
          ))}
          <div className="flex flex-wrap items-center gap-2">
            <span className="w-24 font-mono text-xs text-muted-foreground">
              trạng thái
            </span>
            <Button>
              <CheckCircleIcon data-icon="inline-start" />
              Xác nhận vi phạm
            </Button>
            <Button disabled>
              <Spinner data-icon="inline-start" />
              Đang lưu
            </Button>
            <Button size="icon" variant="outline" aria-label="Tìm kiếm">
              <MagnifyingGlassIcon />
            </Button>
          </div>
        </div>
      </Panel>

      <div className="grid gap-6 xl:grid-cols-2">
        <Panel title="Biểu mẫu">
          <FieldGroup>
            <Field>
              <FieldLabel htmlFor="ds-code">Số báo danh</FieldLabel>
              <Input id="ds-code" defaultValue="TS0042" />
              <FieldDescription>Mô tả ngắn dưới ô nhập.</FieldDescription>
            </Field>
            <Field data-invalid>
              <FieldLabel htmlFor="ds-cccd">Số CCCD</FieldLabel>
              <Input id="ds-cccd" defaultValue="0123" aria-invalid />
              <FieldError>Số CCCD gồm đúng 12 chữ số.</FieldError>
            </Field>
            <Field data-disabled>
              <FieldLabel htmlFor="ds-off">Ô bị khóa</FieldLabel>
              <Input id="ds-off" defaultValue="Không sửa được" disabled />
            </Field>
            <Field>
              <FieldLabel htmlFor="ds-notes">Ghi chú</FieldLabel>
              <Textarea
                id="ds-notes"
                defaultValue="Giám thị 2 đang tới ghế D5."
              />
            </Field>
            <Field>
              <FieldLabel>Phòng</FieldLabel>
              <Select
                items={{ A101: "Phòng A101", A102: "Phòng A102" }}
                value={room}
                onValueChange={(v) => v && setRoom(String(v))}
              >
                <SelectTrigger aria-label="Phòng">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectGroup>
                    <SelectItem value="A101">Phòng A101</SelectItem>
                    <SelectItem value="A102">Phòng A102</SelectItem>
                  </SelectGroup>
                </SelectContent>
              </Select>
            </Field>
          </FieldGroup>
        </Panel>

        <Panel title="Lựa chọn">
          <div className="flex flex-col gap-5">
            <ToggleGroup
              value={[mode]}
              onValueChange={(v) => v[0] && setMode(v[0])}
              variant="outline"
              aria-label="Hình thức thi"
            >
              <ToggleGroupItem value="HALL">Tại phòng</ToggleGroupItem>
              <ToggleGroupItem value="CBT">Trên máy</ToggleGroupItem>
              <ToggleGroupItem value="REMOTE">Từ xa</ToggleGroupItem>
            </ToggleGroup>
            <label className="flex items-center gap-2 text-sm">
              <Checkbox defaultChecked /> Giám thị chứng kiến
            </label>
            <label className="flex items-center gap-2 text-sm">
              <Switch defaultChecked /> Bật hành vi V04 — dùng điện thoại
            </label>
            <RadioGroup defaultValue="witnessed" aria-label="Lý do">
              <label className="flex items-center gap-2 text-sm">
                <RadioGroupItem value="witnessed" /> Tận mắt chứng kiến
              </label>
              <label className="flex items-center gap-2 text-sm">
                <RadioGroupItem value="evidence" /> Bằng chứng rõ ràng
              </label>
            </RadioGroup>
            <div className="flex items-center gap-2 text-sm">
              Mở bảng lệnh <Kbd>Ctrl</Kbd>
              <Kbd>K</Kbd>
            </div>
          </div>
        </Panel>
      </div>

      <div className="grid gap-6 xl:grid-cols-2">
        <Panel title="Phản hồi">
          <div className="flex flex-col gap-4">
            <Alert>
              <CheckCircleIcon />
              <AlertTitle>Toàn vẹn bằng chứng</AlertTitle>
              <AlertDescription>
                SHA-256 tính lại khớp với giá trị lúc thu thập.
              </AlertDescription>
            </Alert>
            <Alert variant="destructive">
              <WarningIcon />
              <AlertTitle>Tệp đã bị thay đổi</AlertTitle>
              <AlertDescription>
                SHA-256 không khớp — báo ngay cho trưởng điểm thi.
              </AlertDescription>
            </Alert>
            <div className="flex items-center gap-3 text-sm">
              <Progress
                value={63}
                className="w-40"
                aria-label="Xác suất hợp nhất"
              />
              63%
            </div>
            <div className="flex items-center gap-3">
              <Skeleton className="h-5 w-40" />
              <Spinner aria-label="Đang tải" />
            </div>
          </div>
        </Panel>

        <Panel title="Trạng thái trống">
          <Empty className="border">
            <EmptyHeader>
              <EmptyTitle>Chưa có bằng chứng</EmptyTitle>
              <EmptyDescription>
                Lời nhắc hướng dẫn việc cần làm tiếp, không xin lỗi, không mơ
                hồ.
              </EmptyDescription>
            </EmptyHeader>
          </Empty>
        </Panel>
      </div>

      <Panel title="Bảng và thẻ">
        <Tabs defaultValue="table">
          <TabsList>
            <TabsTrigger value="table">Bảng</TabsTrigger>
            <TabsTrigger value="other">Thẻ khác</TabsTrigger>
          </TabsList>
          <TabsContent value="table" className="pt-3">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Phòng</TableHead>
                  <TableHead>Ghế</TableHead>
                  <TableHead>Hành vi</TableHead>
                  <TableHead>Mức độ</TableHead>
                  <TableHead className="text-right">Xác suất</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {(
                  [
                    ["A101", "C4", "Sử dụng điện thoại", "critical", 91],
                    ["A101", "B2", "Nhìn bài người khác", "medium", 63],
                    ["A102", "D5", "Tài liệu, phao", "high", 74],
                  ] as const
                ).map(([r, s, b, sev, p]) => (
                  <TableRow key={`${r}${s}`}>
                    <TableCell className="font-mono">{r}</TableCell>
                    <TableCell className="font-mono">{s}</TableCell>
                    <TableCell>{b}</TableCell>
                    <TableCell>
                      <Badge variant={sev}>
                        {sev === "critical"
                          ? "Nghiêm trọng"
                          : sev === "high"
                            ? "Cao"
                            : "Trung bình"}
                      </Badge>
                    </TableCell>
                    <TableCell className="text-right tabular-nums">
                      {p}%
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </TabsContent>
          <TabsContent value="other" className="pt-3 text-sm">
            Nội dung thẻ thứ hai.
          </TabsContent>
        </Tabs>
      </Panel>
    </div>
  )
}
