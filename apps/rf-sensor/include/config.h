// Cấu hình cảm biến RF — không chứa bí mật (truyền qua USB nối tiếp tới Edge).
#pragma once
#include <stdint.h>

#ifndef SENSOR_ID
#define SENSOR_ID "rf-01"  // đặt khác nhau cho từng cảm biến trong phòng; khớp với rf_sensors của Edge
#endif

#define SERIAL_BAUD 921600
#define REPORT_MS 1000          // chu kỳ gửi báo cáo tổng hợp
#define DWELL_MS 200            // thời gian dừng trên mỗi kênh Wi-Fi khi quét probe request
#define MAX_OBS_PER_REPORT 64   // giới hạn số thiết bị mỗi báo cáo (giữ các tín hiệu mạnh nhất)
#define MAX_TABLE 512           // giới hạn bộ nhớ bảng tổng hợp trong một chu kỳ
#define QUEUE_LEN 256           // hàng đợi quan sát thô giữa callback radio và vòng chính

// Ưu tiên kênh 1/6/11 (thiết bị quét probe trên mọi kênh, đa số AP ở 3 kênh này)
static const uint8_t CHANNELS[] = {1, 6, 11, 1, 6, 11, 2, 3, 4, 5, 7, 8, 9, 10, 12, 13};
