// ARGUS — trang giới thiệu: hiện dần theo phần, chuyển động nhẹ của ảnh màn đầu, và bộ thử niêm phong.
// Bộ thử tính THẬT trên trình duyệt: lá = SHA-256(0x00 ‖ dữ liệu), nút = SHA-256(0x01 ‖ trái ‖ phải) (RFC 9162,
// cùng cách Core niêm phong ca thi). Không có JavaScript: trang vẫn đọc được đủ, chỉ thiếu phần tự tính lại.
(() => {
  window.argusReady = true
  const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches

  // ── Hiện dần: mỗi phần tử theo thứ tự trong phần của nó, lệch 80 ms ──
  const reveals = [...document.querySelectorAll(".reveal")]
  const groups = new Map()
  for (const el of reveals) {
    const host = el.closest("section, footer") || document.body
    const n = groups.get(host) || 0
    el.style.setProperty("--i", String(Math.min(n, 6)))
    groups.set(host, n + 1)
  }
  if ("IntersectionObserver" in window && !reduce) {
    const io = new IntersectionObserver(
      (entries) => {
        for (const e of entries) {
          if (e.isIntersecting) {
            e.target.classList.add("is-in")
            io.unobserve(e.target)
          }
        }
      },
      { rootMargin: "0px 0px -8% 0px", threshold: 0.12 },
    )
    reveals.forEach((el) => io.observe(el))
  } else {
    reveals.forEach((el) => el.classList.add("is-in"))
  }

  // ── Ảnh màn đầu: phóng nhẹ theo cuộn (chỉ transform) ──
  const heroImg = document.querySelector(".hero__shot img")
  if (heroImg && !reduce) {
    let ticking = false
    const update = () => {
      const r = heroImg.getBoundingClientRect()
      const progress = Math.min(1, Math.max(0, -r.top / Math.max(1, r.height)))
      heroImg.style.transform = `scale(${1 + progress * 0.06}) translateY(${progress * 18}px)`
      ticking = false
    }
    window.addEventListener("scroll", () => {
      if (!ticking) {
        ticking = true
        requestAnimationFrame(update)
      }
    }, { passive: true })
  }

  // ── Bộ thử niêm phong ──
  const demo = document.getElementById("seal-demo")
  const stamp = document.getElementById("stamp")
  if (!demo || !stamp) return
  if (!window.crypto || !crypto.subtle) {
    stamp.classList.add("is-pressed")
    document.getElementById("root-sealed").textContent = "trình duyệt này không có Web Crypto — không tự tính lại được"
    return
  }

  const enc = new TextEncoder()
  const items = [...demo.querySelectorAll(".leaves li")]
  const minutes = document.getElementById("minutes")
  const original = minutes.value
  const sealedEl = document.getElementById("root-sealed")
  const nowEl = document.getElementById("root-now")
  const verdict = document.getElementById("verdict-text")
  const word = document.getElementById("stamp-word")
  const restore = document.getElementById("restore")

  const hex = (b) => [...b].map((x) => x.toString(16).padStart(2, "0")).join("")
  const short = (h) => `${h.slice(0, 12)}…${h.slice(-6)}`
  const sha = async (...parts) => {
    const len = parts.reduce((n, p) => n + p.length, 0)
    const buf = new Uint8Array(len)
    let o = 0
    for (const p of parts) {
      buf.set(p, o)
      o += p.length
    }
    return new Uint8Array(await crypto.subtle.digest("SHA-256", buf))
  }
  const leafData = (li) => {
    const name = li.querySelector(".leaves__name").textContent.replace(" — sửa thử", "").trim()
    const ta = li.querySelector("textarea")
    const content = ta ? ta.value : li.querySelector(".leaves__data").dataset.content
    return enc.encode(`${name}\n${content}`)
  }
  const leaf = (data) => sha(new Uint8Array([0]), data)
  const mth = async (hashes) => {
    if (hashes.length === 1) return hashes[0]
    let k = 1
    while (k * 2 < hashes.length) k *= 2
    return sha(new Uint8Array([1]), await mth(hashes.slice(0, k)), await mth(hashes.slice(k)))
  }

  let sealedLeaves = []
  let sealedRoot = ""
  let pending = 0

  async function compute() {
    const leaves = await Promise.all(items.map((li) => leaf(leafData(li))))
    const root = hex(await mth(leaves))
    return { leaves: leaves.map(hex), root }
  }

  async function render() {
    const ticket = ++pending
    const { leaves, root } = await compute()
    if (ticket !== pending) return // đã có lần gõ mới hơn
    items.forEach((li, i) => {
      li.querySelector(".leaves__hash").textContent = `lá ${short(leaves[i])}`
      li.classList.toggle("is-changed", leaves[i] !== sealedLeaves[i])
    })
    nowEl.textContent = root
    const ok = root === sealedRoot
    stamp.classList.toggle("is-broken", !ok)
    word.textContent = ok ? "HỢP LỆ" : "ĐÃ VỠ"
    verdict.classList.toggle("is-broken", !ok)
    verdict.textContent = ok
      ? "Niêm phong hợp lệ: bằng chứng trùng khớp từng byte."
      : "Niêm phong KHÔNG hợp lệ: biên bản đã bị sửa sau khi niêm phong — gốc tính lại khác gốc đã ký."
    restore.hidden = ok
  }

  ;(async () => {
    const first = await compute()
    sealedLeaves = first.leaves
    sealedRoot = first.root
    sealedEl.textContent = sealedRoot
    await render()
  })()

  let timer
  minutes.addEventListener("input", () => {
    clearTimeout(timer)
    timer = setTimeout(render, 90)
  })
  restore.addEventListener("click", () => {
    minutes.value = original
    render()
    minutes.focus()
  })

  // Đóng dấu khi biên bản hiện ra
  if ("IntersectionObserver" in window && !reduce) {
    const so = new IntersectionObserver((entries) => {
      if (entries.some((e) => e.isIntersecting)) {
        stamp.classList.add("is-pressed")
        so.disconnect()
      }
    }, { threshold: 0.4 })
    so.observe(stamp)
  } else {
    stamp.classList.add("is-pressed")
  }
})()
