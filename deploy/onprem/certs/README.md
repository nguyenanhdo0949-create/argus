# Chứng chỉ TLS do đơn vị tự cấp (tùy chọn)

Chỉ dùng khi **không** dùng CA nội bộ của Caddy (`ARGUS_TLS=internal`, mặc định) hay ACME. Đặt chuỗi chứng chỉ
(fullchain, PEM) và khóa riêng (PEM) vào thư mục này rồi khai báo trong `.env`:

```
ARGUS_TLS="/certs/fullchain.pem /certs/privkey.pem"
```

Chứng chỉ phải có SAN là tên miền trong `ARGUS_DOMAIN`. Thư mục được gắn **chỉ đọc** vào Caddy; tệp `*.pem`/`*.key`
không bao giờ được commit (`.gitignore`). Gia hạn: thay tệp rồi `docker compose restart caddy`.
