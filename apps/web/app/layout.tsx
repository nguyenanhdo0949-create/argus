import type { Metadata, Viewport } from "next"
import { Be_Vietnam_Pro, JetBrains_Mono } from "next/font/google"

import "./globals.css"
import { Providers } from "@/components/providers"
import { cn } from "@/lib/utils"

const beVietnam = Be_Vietnam_Pro({
  subsets: ["latin", "vietnamese"],
  weight: ["400", "500", "600", "700"],
  variable: "--font-be-vietnam",
  display: "swap",
})

const jetbrains = JetBrains_Mono({
  subsets: ["latin", "vietnamese"],
  weight: ["400", "500"],
  variable: "--font-jetbrains",
  display: "swap",
})

export const metadata: Metadata = {
  title: { default: "ARGUS Console", template: "%s — ARGUS" },
  description: "Giám sát thi cử thời gian thực, xử lý vụ việc và bằng chứng có thể kiểm chứng.",
  applicationName: "ARGUS",
  robots: { index: false, follow: false },
}

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: dark)", color: "#0c1222" },
    { media: "(prefers-color-scheme: light)", color: "#f5f6fa" },
  ],
}

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="vi" suppressHydrationWarning className={cn("antialiased", beVietnam.variable, jetbrains.variable)}>
      <body>
        <Providers>{children}</Providers>
      </body>
    </html>
  )
}
