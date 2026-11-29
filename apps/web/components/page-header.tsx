import type * as React from "react"

import { cn } from "@/lib/utils"

/** Tiêu đề trang: một câu mô tả việc người dùng làm ở đây + các thao tác chính bên phải. */
export function PageHeader({
  title,
  description,
  actions,
  className,
}: {
  title: string
  description?: React.ReactNode
  actions?: React.ReactNode
  className?: string
}) {
  return (
    <header className={cn("flex flex-wrap items-end gap-3", className)}>
      <div className="flex min-w-0 flex-col gap-1">
        <h2 className="text-xl font-semibold">{title}</h2>
        {description && (
          <p className="max-w-3xl text-sm text-muted-foreground">
            {description}
          </p>
        )}
      </div>
      {actions && (
        <div className="ml-auto flex flex-wrap items-center gap-2">
          {actions}
        </div>
      )}
    </header>
  )
}

/** Khối nội dung có tiêu đề nhỏ — dùng trong trang chi tiết. */
export function Panel({
  title,
  actions,
  children,
  className,
}: {
  title: string
  actions?: React.ReactNode
  children: React.ReactNode
  className?: string
}) {
  return (
    <section
      className={cn("flex flex-col border bg-card", className)}
      aria-label={title}
    >
      <div className="flex items-center gap-2 border-b px-4 py-2.5">
        <h3 className="text-sm font-semibold">{title}</h3>
        {actions && (
          <div className="ml-auto flex items-center gap-2">{actions}</div>
        )}
      </div>
      <div className="flex flex-col gap-3 p-4">{children}</div>
    </section>
  )
}
