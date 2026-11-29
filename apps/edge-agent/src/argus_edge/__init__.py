"""ARGUS Edge Agent — chạy tại điểm thi: thị giác máy tính, lưu-và-chuyển tiếp, ghi bằng chứng.

Nguyên tắc (Phần V.2 của kế hoạch):
- Video KHÔNG rời điểm thi; chỉ sự kiện + clip bằng chứng ngắn (đã băm SHA-256) được tải lên.
- Mất mạng không mất dữ liệu: mọi sự kiện ghi vào SQLite trước, gửi sau (idempotent theo event_id).
- Mẫu sinh trắc không bao giờ xuống Edge: Edge gửi embedding thăm dò để Core so 1:1.
"""

__version__ = "2.0.0"
