# Root CA của máy chủ ARGUS

Đặt tệp `server-ca.crt` (bản sao của `argus-root-ca.crt` in ra lúc cài máy chủ bằng CA nội bộ) vào thư mục này.
Tệp chỉ chứa chứng chỉ CÔNG KHAI — không đặt khóa riêng ở đây. Bỏ trống nếu Core dùng chứng chỉ công khai
(đặt `ARGUS_EDGE_SERVER_CA_FILE=` rỗng trong `.env`).
