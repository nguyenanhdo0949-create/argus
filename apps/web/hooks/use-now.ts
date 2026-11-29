import * as React from "react"

/** Thời điểm hiện tại cập nhật theo nhịp — giữ render thuần (không gọi Date.now() trong thân render). */
export function useNow(intervalMs = 1000) {
  const [now, setNow] = React.useState(() => Date.now())
  React.useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), intervalMs)
    return () => clearInterval(t)
  }, [intervalMs])
  return now
}
