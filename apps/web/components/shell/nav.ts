import {
  BroadcastIcon,
  ChartLineIcon,
  CpuIcon,
  DatabaseIcon,
  DeviceMobileIcon,
  DoorIcon,
  ExamIcon,
  QueueIcon,
  ScrollIcon,
  ShieldCheckIcon,
  SirenIcon,
  SlidersHorizontalIcon,
  StudentIcon,
  UsersIcon,
  type Icon,
} from "@phosphor-icons/react"

export type NavItem = {
  href: string
  label: string
  icon: Icon
  perm: string[]
  badge?: "queue"
}
export type NavGroup = { label: string; items: NavItem[] }

/** Điều hướng theo quyền: chỉ hiện mục mà người dùng có ít nhất một quyền tương ứng. */
export const NAV: NavGroup[] = [
  {
    label: "Giám sát",
    items: [
      {
        href: "/",
        label: "Trung tâm chỉ huy",
        icon: BroadcastIcon,
        perm: ["incident.read", "live.view", "alert.handle"],
      },
      {
        href: "/triage",
        label: "Hàng đợi xử lý",
        icon: QueueIcon,
        perm: ["alert.handle"],
        badge: "queue",
      },
      {
        href: "/incidents",
        label: "Vụ việc",
        icon: SirenIcon,
        perm: ["incident.read"],
      },
      {
        href: "/proctor",
        label: "Chế độ giám thị",
        icon: DeviceMobileIcon,
        perm: ["alert.handle"],
      },
    ],
  },
  {
    label: "Kỳ thi",
    items: [
      {
        href: "/exams",
        label: "Kỳ thi và ca thi",
        icon: ExamIcon,
        perm: ["exam.read"],
      },
      {
        href: "/candidates",
        label: "Thí sinh",
        icon: StudentIcon,
        perm: ["candidate.read"],
      },
      {
        href: "/rooms",
        label: "Phòng thi",
        icon: DoorIcon,
        perm: ["exam.read"],
      },
    ],
  },
  {
    label: "Hạ tầng và phân tích",
    items: [
      {
        href: "/devices",
        label: "Thiết bị và Edge",
        icon: CpuIcon,
        perm: ["device.manage"],
      },
      {
        href: "/reports",
        label: "Báo cáo và hậu kiểm",
        icon: ChartLineIcon,
        perm: ["analytics.run", "report.export"],
      },
    ],
  },
  {
    label: "Quản trị",
    items: [
      {
        href: "/admin/users",
        label: "Người dùng",
        icon: UsersIcon,
        perm: ["user.manage"],
      },
      {
        href: "/admin/policies",
        label: "Hồ sơ chính sách",
        icon: SlidersHorizontalIcon,
        perm: ["policy.manage"],
      },
      {
        href: "/admin/audit",
        label: "Nhật ký kiểm toán",
        icon: ScrollIcon,
        perm: ["audit.read"],
      },
      {
        href: "/admin/retention",
        label: "Lưu giữ dữ liệu",
        icon: DatabaseIcon,
        perm: ["retention.manage"],
      },
      {
        href: "/admin/privacy",
        label: "Quyền chủ thể dữ liệu",
        icon: ShieldCheckIcon,
        perm: ["privacy.dsr"],
      },
    ],
  },
]

export function visibleNav(can: (p: string) => boolean): NavGroup[] {
  return NAV.map((g) => ({
    ...g,
    items: g.items.filter((i) => i.perm.some(can)),
  })).filter((g) => g.items.length > 0)
}

export function titleFor(pathname: string): string {
  for (const g of NAV) {
    for (const i of g.items) {
      if (i.href === "/" ? pathname === "/" : pathname.startsWith(i.href))
        return i.label
    }
  }
  if (pathname.startsWith("/live")) return "Phòng thi trực tiếp"
  if (pathname.startsWith("/sessions")) return "Ca thi"
  if (pathname.startsWith("/account")) return "Tài khoản"
  if (pathname.startsWith("/design")) return "Thư viện giao diện"
  return "ARGUS"
}
