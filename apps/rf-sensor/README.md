# ARGUS RF Sensor (ESP32)

Cảm biến **thu thụ động** quảng bá Bluetooth LE và Wi-Fi probe request trong phòng thi (Lớp L4, P5.5).
Không phát sóng gây nhiễu — phá sóng/chặn sóng di động là hành vi bị cấm theo Luật Tần số vô tuyến
điện nếu không được cơ quan có thẩm quyền cho phép; ARGUS chỉ **phát hiện** để giám thị xác minh.

## Phần cứng

| Thành phần | Gợi ý |
|---|---|
| Vi điều khiển | ESP32-DevKitC (ESP32-WROOM-32) hoặc ESP32-S3-DevKitC |
| Số lượng | ≥ 4 cảm biến/phòng (góc phòng), cao 1,5–2 m, tránh sát kim loại |
| Kết nối | USB tới máy Edge (cấp nguồn + dữ liệu); hub USB có nguồn nếu nhiều cảm biến |

Với 3 cảm biến hệ thống vẫn định vị được nhưng không ước lượng được công suất phát chưa biết của thiết
bị ⇒ sai số lớn hơn rõ rệt (xem `docs/evaluation/rf.md`).

## Biên dịch và nạp

```powershell
pip install platformio
pio run -e esp32dev
pio run -e esp32dev -t upload --upload-port COM5
```

Đặt `SENSOR_ID` khác nhau cho từng cảm biến (sửa `include/config.h` hoặc thêm
`-DSENSOR_ID=\"rf-02\"` vào `build_flags`). **Trạng thái:** mã nguồn chưa được biên dịch trong môi trường
phát triển hiện tại (không có PlatformIO/ESP-IDF); cần build và chạy thử trên phần cứng trước khi triển khai.

## Giao thức (USB nối tiếp 921600 baud, mỗi dòng một JSON)

```text
→ {"v":1,"type":"hello","sensor":"rf-01","fw":"0.1.0","salted":false}
← {"cmd":"salt","v":"<64 hex>"}              (Edge gửi đầu ca và mỗi khi nhận "hello")
→ {"v":1,"type":"salt_ok",...}
→ {"v":1,"type":"rf","sensor":"rf-01","t":123456,"salted":true,"drop":0,
   "obs":[{"k":"b","id":"<16 hex>","r":-67.2,"rm":-63,"n":5,"c":76,"ra":1},
          {"k":"w","id":"<16 hex>","r":-71.0,"rm":-70,"n":2,"ch":6,"ra":1}]}
```

| Trường | Ý nghĩa |
|---|---|
| `k` | `b` = quảng bá BLE, `w` = Wi-Fi probe request |
| `id` | HMAC-SHA256(muối, loại‖MAC) cắt 64 bit — **không phải MAC** |
| `r` / `rm` / `n` | RSSI trung bình / lớn nhất (dBm) / số gói trong chu kỳ 1 s |
| `c` | Mã công ty BLE (Bluetooth SIG), vd 76 = Apple, 117 = Samsung, 224 = Google |
| `ch` | Kênh Wi-Fi nơi bắt được probe |
| `ra` | Địa chỉ ngẫu nhiên hóa (riêng tư) |

## Quyền riêng tư

- MAC thô chỉ tồn tại trong RAM của ESP32 vài mili-giây (băm xong xóa ngay); không ghi, không gửi.
- Muối mới cho mỗi ca thi ⇒ không thể nối định danh giữa các ca (không theo dõi người dài hạn), nhưng mọi
  cảm biến trong phòng dùng chung muối ⇒ định vị được trong ca.
- Không đọc nội dung gói tin, SSID hay dữ liệu người dùng.

## Kiểm thử không cần phần cứng

```powershell
apps/edge-agent/.venv/Scripts/argus-edge rf-sim var/rf.tsv --config cfg.json --phone-seat C3
apps/edge-agent/.venv/Scripts/argus-edge rf-replay var/rf.tsv --config cfg.json
```
