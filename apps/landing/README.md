# Trang giới thiệu ARGUS (`apps/landing`)

Trang tĩnh một tệp HTML + CSS + JS thuần, **không bước build, không tải tài nguyên ngoài** (phông Be Vietnam Pro tự
lưu, giấy phép SIL OFL — `fonts/OFL.txt`). Mở được trực tiếp từ ổ đĩa hoặc bất kỳ máy chủ tĩnh nào.

```bash
py -3.12 -m http.server 8090 --bind 127.0.0.1 --directory apps/landing     # http://127.0.0.1:8090
```

## Nội dung và nguồn số liệu

Mọi con số trên trang lấy từ báo cáo đã đo trong repo — sửa số thì sửa cả nguồn:

| Trên trang | Nguồn |
|---|---|
| 6,9 ms CUDA, 6 camera × 7,3 khung/s | `docs/evaluation/performance.md` |
| 0 mất · 0 trùng, gửi bù 5,5 s | `docs/ops/reliability.md` |
| 1,9 s / 1.000 thí sinh, 13 s phân công | `docs/evaluation/optimizer.md` |
| 142 s build, 34 s cài, 30/30 nghiệm thu, 26 s Edge | `docs/install/onprem.md` |
| LFW AUC 0,995, FAR 0,1%; bộ tổng hợp 6/6 | `docs/evaluation/report.md` |

Ảnh trong `img/` chụp từ ARGUS Console thật với **dữ liệu mô phỏng** (tên tổ hợp ngẫu nhiên, không có hình ảnh người
thật) — tạo lại: `scripts/showcase.py` → `scripts/capture_screens.mjs` (xem đầu tệp), rồi chuyển WebP.

**Bộ thử niêm phong** (`app.js`) tính SHA-256/Merkle theo RFC 9162 ngay trên trình duyệt bằng Web Crypto, đúng hàm
`argus_api.domain.merkle.merkle_root` của Core (đã đối chiếu: cùng dữ liệu cho cùng gốc `7644c1c4…6280f`). Dữ liệu
trong biên bản là ví dụ minh họa.

## Xuất bản lên GitHub Pages (cùng trang tài liệu)

Các liên kết `docs/…` trỏ tới trang MkDocs đặt dưới thư mục con `docs/`:

```bash
rm -rf public && cp -r apps/landing public
uvx --with-requirements docs/requirements.txt --from mkdocs mkdocs build --strict -d public/docs
# đẩy thư mục public/ lên nhánh gh-pages (hoặc dùng actions/upload-pages-artifact)
```
