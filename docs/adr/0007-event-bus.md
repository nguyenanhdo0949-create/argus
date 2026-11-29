# ADR-0007 — NATS JetStream trong Core; Edge ↔ Core qua HTTPS + mTLS

**Trạng thái:** Đã chấp nhận (P1–P6) — sửa đổi kế hoạch ban đầu

## Bối cảnh

Kế hoạch dự định nối Edge vào NATS bằng leaf node. Khi xây, Edge cần: đi qua proxy/tường lửa của trường, xác thực bằng chứng chỉ thu hồi được ngay, và không mất/không trùng sự kiện khi mất mạng.

## Quyết định

Trong Core: NATS JetStream làm bus realtime (không bền) và sự kiện miền (bền, đi qua bảng outbox trong cùng giao dịch, at-least-once, bên nhận idempotent). Edge → Core: HTTPS JSON có chứng chỉ client (mTLS), lô sự kiện mang `seq` tăng dần; Core idempotent theo (Edge, seq); Edge giữ hàng đợi SQLite và gửi bù.

## Phương án đã cân nhắc

- NATS leaf node tới Edge: thêm cổng và giao thức phải mở qua mạng trường.
- Kafka: quá nặng cho on-prem trường học.

## Hệ quả

- (+) Chỉ một cổng HTTPS (8443) cho Edge; thu hồi Edge có hiệu lực ngay (so dấu vân tay chứng chỉ).
- (+) Chaos test mất mạng/Core ngừng: 0 sự kiện mất, 0 sự kiện trùng.
- (−) Edge không nhận đẩy từ Core; cấu hình được kéo theo chu kỳ (heartbeat).

## Kiểm chứng trong mã

- `apps/edge-agent/src/argus_edge/client.py`
- `apps/api/src/argus_api/services/ingest.py`
- `apps/api/src/argus_api/services/outbox.py`
- `tests/chaos/edge_core_outage.py`
