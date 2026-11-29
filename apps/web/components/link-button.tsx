import type { VariantProps } from "class-variance-authority"
import Link from "next/link"
import type * as React from "react"

import { buttonVariants } from "@/components/ui/button"
import { cn } from "@/lib/utils"

/**
 * Liên kết điều hướng mang hình dáng nút. Dùng thẻ <a> thật (vai trò "link") — trình đọc màn hình
 * thông báo đúng là chuyển trang, không phải thao tác.
 */
export function LinkButton({
  className,
  variant,
  size,
  ...props
}: React.ComponentProps<typeof Link> & VariantProps<typeof buttonVariants>) {
  return (
    <Link
      data-slot="button"
      className={cn(buttonVariants({ variant, size }), className)}
      {...props}
    />
  )
}
