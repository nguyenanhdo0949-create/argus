import type { MetadataRoute } from "next"

/** PWA cho chế độ giám thị trên điện thoại (cài ra màn hình chính, mở thẳng danh sách cảnh báo). */
export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "ARGUS — Giám thị",
    short_name: "ARGUS",
    description: "Cảnh báo phòng thi theo thời gian thực cho giám thị",
    start_url: "/proctor",
    scope: "/",
    display: "standalone",
    orientation: "portrait",
    background_color: "#0c1222",
    theme_color: "#0c1222",
    lang: "vi",
    icons: [
      { src: "/icon.svg", sizes: "any", type: "image/svg+xml", purpose: "any" },
    ],
  }
}
