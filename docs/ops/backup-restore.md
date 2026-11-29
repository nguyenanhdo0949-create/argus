# Sao lưu và khôi phục — runbook (P6.4)

## 1. Cần sao lưu những gì

| Thành phần | Chứa | Cách sao lưu | Ghi chú |
|---|---|---|---|
| PostgreSQL | Toàn bộ nghiệp vụ, sự kiện, vụ việc, nhật ký kiểm toán chuỗi băm, niêm phong | `pg_dump -Fc` hằng ngày (chạy trực tuyến, ảnh chụp nhất quán) + lưu WAL nếu cần RPO < 24 h | Dữ liệu nhạy cảm đã mã hóa trường — bản sao lưu vô dụng nếu không có KEK |
| Kho đối tượng (S3/SeaweedFS) | Clip, ảnh, âm thanh bằng chứng | Đồng bộ bucket sang đích thứ hai (bật versioning nếu có) | Băm SHA-256 từng tệp nằm trong CSDL + niêm phong |
| Khóa | `ARGUS_KEK_B64`, `ARGUS_SIGNING_KEY_B64`, `ARGUS_JWT_SECRET`, thư mục PKI Edge (`ARGUS_PKI_DIR`) | Lưu **tách biệt** với bản sao CSDL (két an toàn/KMS, 2 người giữ) | Mất KEK = mất dữ liệu C3/C4; lộ KEK cùng bản sao lưu = lộ dữ liệu |
| Cấu hình | `.env`/biến môi trường, `Caddyfile`, compose | Kho cấu hình có kiểm soát phiên bản (không chứa bí mật) | |

Đích sao lưu phải nằm **ngoài** máy chủ ARGUS (máy/kho khác, tốt nhất khác địa điểm); giữ ít nhất 7 bản hằng ngày + 4 bản
hằng tuần; kiểm tra khôi phục ít nhất mỗi tháng và trước mỗi kỳ thi lớn.

## 2. Diễn tập tự động

```powershell
py -3.12 -m uv run python scripts/backup_restore_drill.py [--keep-db]
```

Kịch bản: `pg_dump` trực tuyến → tải toàn bộ kho đối tượng → khôi phục vào CSDL mới `argus_drill_<thời điểm>` (không đụng
CSDL đang chạy) → kiểm chứng: chuỗi băm kiểm toán của **mọi** tổ chức; **mọi** niêm phong (tính lại gốc Merkle từ bằng
chứng + kiểm chữ ký Ed25519); mọi bằng chứng VERIFIED có trong bản sao kho và đúng SHA-256; số dòng các bảng lạnh khớp
nguồn → xóa CSDL diễn tập; báo cáo `var/backup/<thời điểm>/drill.json`.

**Kết quả (29/11/2026, máy dev, đang chịu tải soak 120 người dùng):**

| Bước | Kết quả |
|---|---|
| `pg_dump -Fc -Z6` | 51,0 MB trong **5,8 s**, hệ thống vẫn phục vụ |
| Sao kho đối tượng | 4 tệp, 0,8 MB, 0,4 s |
| Khôi phục vào CSDL mới | **10,3 s** |
| Chuỗi kiểm toán | 12.411 bản ghi / 2 tổ chức — nguyên vẹn |
| Niêm phong ca thi | 1/1 đúng (gốc Merkle + chữ ký) |
| Bằng chứng | 4/4 khớp SHA-256 |
| Bảng lạnh (11 bảng) | Khớp nguồn |

RTO ước tính cho quy mô tương tự: vài phút (khôi phục CSDL + trỏ Core sang + khởi động lại). RPO = chu kỳ sao lưu (24 h
với dump hằng ngày; phút với lưu WAL liên tục). Dữ liệu từ phòng thi trong lúc Core ngừng **không mất**: Edge lưu-chuyển
tiếp và gửi bù khi Core chạy lại (xem [reliability.md](reliability.md)).

## 3. Khôi phục thật (khi sự cố)

1. Dừng Core (API + worker) để không ghi thêm vào CSDL hỏng; giữ nguyên CSDL hỏng để điều tra.
2. Tạo CSDL mới, `pg_restore -d <csdl_mới> <bản sao>`; khôi phục bucket bằng chứng nếu hỏng.
3. Nạp **đúng** KEK, khóa ký, JWT secret, thư mục PKI Edge của thời điểm sao lưu.
4. Trỏ `ARGUS_DATABASE_URL`/`ARGUS_DATABASE_APP_URL` sang CSDL mới; khởi động Core; chạy `GET /api/v1/audit/verify` (vai
   trò kiểm toán) và `GET /api/v1/sessions/{id}/seal` cho các ca gần nhất — phải `valid: true`.
5. Edge tự kết nối lại và gửi bù sự kiện còn trong hàng đợi (idempotent — không tạo trùng).
6. Ghi biên bản sự cố; nếu nghi lộ dữ liệu ⇒ [docs/compliance/breach-response.md](../compliance/breach-response.md).
