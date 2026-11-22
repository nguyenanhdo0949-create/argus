// ═══════════════════════════════════════════════════════════
//  ARGUS RF Sensor — ESP32 thu thụ động quảng bá BLE + Wi-Fi probe request
//
//  - Chỉ THU (không phát gây nhiễu — phá sóng là vi phạm Luật Tần số vô tuyến điện).
//  - Không bao giờ xuất địa chỉ MAC thô: định danh = HMAC-SHA256(muối, loại‖MAC) cắt 64 bit.
//    Muối ngẫu nhiên khi khởi động; Edge gửi muối chung theo ca thi cho mọi cảm biến trong phòng
//    để cùng một thiết bị có cùng định danh ở mọi cảm biến (cần cho định vị RSSI) nhưng không liên
//    kết được giữa các ca thi.
//  - Không đọc nội dung gói tin; chỉ RSSI, kênh, cờ địa chỉ ngẫu nhiên, mã công ty BLE (≤ 2 byte).
//
//  Giao thức (JSON mỗi dòng, USB nối tiếp 921600 baud):
//    → {"v":1,"type":"hello","sensor":"rf-01","fw":"0.1.0"}
//    → {"v":1,"type":"rf","sensor":"rf-01","t":123456,"salted":true,"drop":0,
//       "obs":[{"k":"b","id":"<16 hex>","r":-67.2,"rm":-63,"n":5,"c":76,"ra":1},
//              {"k":"w","id":"<16 hex>","r":-71.0,"rm":-70,"n":2,"ch":6,"ra":1}]}
//    ← {"cmd":"salt","v":"<hex 32..64>"}   ← {"cmd":"ping"}  → {"v":1,"type":"pong",...}
// ═══════════════════════════════════════════════════════════
#include <Arduino.h>
#include <ArduinoJson.h>
#include <NimBLEDevice.h>
#include <WiFi.h>
#include <esp_random.h>
#include <esp_wifi.h>
#include <mbedtls/md.h>

#include <algorithm>
#include <map>
#include <vector>

#include "config.h"

#ifndef ARGUS_FW_VERSION
#define ARGUS_FW_VERSION "dev"
#endif

namespace {

struct RawObs {
  uint8_t mac[6];
  int8_t rssi;
  uint8_t kind;  // 0 = BLE, 1 = Wi-Fi probe request
  uint8_t channel;
  uint16_t company;  // mã công ty trong manufacturer data BLE; 0xFFFF = không có
  bool random_addr;
};

struct Agg {
  uint8_t kind;
  int16_t rssi_max;
  int32_t rssi_sum;
  uint16_t n;
  uint16_t company;
  uint8_t channel;
  bool random_addr;
};

QueueHandle_t g_queue = nullptr;
volatile uint32_t g_dropped = 0;
std::map<uint64_t, Agg> g_table;
uint8_t g_salt[32];
size_t g_salt_len = 0;
bool g_session_salt = false;
size_t g_channel_idx = 0;
uint32_t g_last_hop = 0, g_last_report = 0;
String g_line;

uint64_t anon_id(const RawObs& o) {
  uint8_t msg[7];
  msg[0] = o.kind;
  memcpy(msg + 1, o.mac, 6);
  uint8_t out[32];
  mbedtls_md_hmac(mbedtls_md_info_from_type(MBEDTLS_MD_SHA256), g_salt, g_salt_len, msg, sizeof(msg), out);
  uint64_t v = 0;
  memcpy(&v, out, sizeof(v));
  return v;
}

void push(const RawObs& o) {
  if (xQueueSend(g_queue, &o, 0) != pdTRUE) g_dropped = g_dropped + 1;
}

// Callback radio Wi-Fi (ngữ cảnh tác vụ Wi-Fi): chỉ lọc và đẩy vào hàng đợi, không băm/không cấp phát
void wifi_rx(void* buf, wifi_promiscuous_pkt_type_t type) {
  if (type != WIFI_PKT_MGMT) return;
  const auto* pkt = static_cast<const wifi_promiscuous_pkt_t*>(buf);
  if (pkt->rx_ctrl.sig_len < 24) return;
  const uint8_t* p = pkt->payload;
  if ((p[0] & 0xFC) != 0x40) return;  // Frame Control: type quản lý (0), subtype probe request (4)
  RawObs o{};
  memcpy(o.mac, p + 10, 6);  // địa chỉ nguồn (Address 2)
  o.rssi = static_cast<int8_t>(pkt->rx_ctrl.rssi);
  o.kind = 1;
  o.channel = pkt->rx_ctrl.channel;
  o.company = 0xFFFF;
  o.random_addr = (o.mac[0] & 0x02) != 0;  // bit "quản trị cục bộ" ⇒ MAC ngẫu nhiên hóa
  push(o);
}

class AdvCallbacks : public NimBLEAdvertisedDeviceCallbacks {
  void onResult(NimBLEAdvertisedDevice* d) override {
    RawObs o{};
    const NimBLEAddress addr = d->getAddress();
    const uint8_t* native = addr.getNative();  // thứ tự byte đảo (little-endian)
    for (int i = 0; i < 6; i++) o.mac[i] = native[5 - i];
    o.rssi = static_cast<int8_t>(d->getRSSI());
    o.kind = 0;
    o.channel = 0;
    o.random_addr = addr.getType() == BLE_ADDR_RANDOM;
    o.company = 0xFFFF;
    if (d->haveManufacturerData()) {
      const std::string m = d->getManufacturerData();
      if (m.size() >= 2) o.company = static_cast<uint8_t>(m[0]) | (static_cast<uint8_t>(m[1]) << 8);
    }
    push(o);
  }
};

void new_random_salt() {
  for (size_t i = 0; i < sizeof(g_salt); i += 4) {
    const uint32_t r = esp_random();
    memcpy(g_salt + i, &r, 4);
  }
  g_salt_len = sizeof(g_salt);
  g_session_salt = false;
}

int hexval(char c) {
  if (c >= '0' && c <= '9') return c - '0';
  if (c >= 'a' && c <= 'f') return c - 'a' + 10;
  if (c >= 'A' && c <= 'F') return c - 'A' + 10;
  return -1;
}

void send_simple(const char* type) {
  JsonDocument doc;
  doc["v"] = 1;
  doc["type"] = type;
  doc["sensor"] = SENSOR_ID;
  doc["fw"] = ARGUS_FW_VERSION;
  doc["salted"] = g_session_salt;
  serializeJson(doc, Serial);
  Serial.println();
}

void handle_command(const String& line) {
  JsonDocument doc;
  if (deserializeJson(doc, line) != DeserializationError::Ok) return;
  const char* cmd = doc["cmd"] | "";
  if (strcmp(cmd, "salt") == 0) {
    const char* hex = doc["v"] | "";
    const size_t len = strlen(hex);
    if (len < 32 || len > 64 || len % 2 != 0) return;
    uint8_t tmp[32];
    for (size_t i = 0; i < len / 2; i++) {
      const int hi = hexval(hex[2 * i]), lo = hexval(hex[2 * i + 1]);
      if (hi < 0 || lo < 0) return;
      tmp[i] = static_cast<uint8_t>((hi << 4) | lo);
    }
    memcpy(g_salt, tmp, len / 2);
    g_salt_len = len / 2;
    g_session_salt = true;
    g_table.clear();  // định danh cũ (muối cũ) không còn ý nghĩa
    send_simple("salt_ok");
  } else if (strcmp(cmd, "ping") == 0) {
    send_simple("pong");
  }
}

void read_commands() {
  while (Serial.available() > 0) {
    const char c = static_cast<char>(Serial.read());
    if (c == '\n') {
      handle_command(g_line);
      g_line = "";
    } else if (g_line.length() < 256) {
      g_line += c;
    }
  }
}

void drain_queue() {
  RawObs o;
  while (xQueueReceive(g_queue, &o, 0) == pdTRUE) {
    const uint64_t id = anon_id(o);
    memset(o.mac, 0, sizeof(o.mac));  // xóa MAC thô ngay sau khi băm
    auto it = g_table.find(id);
    if (it == g_table.end()) {
      if (g_table.size() >= MAX_TABLE) {
        g_dropped = g_dropped + 1;
        continue;
      }
      g_table[id] = Agg{o.kind, o.rssi, o.rssi, 1, o.company, o.channel, o.random_addr};
    } else {
      Agg& a = it->second;
      a.rssi_max = std::max<int16_t>(a.rssi_max, o.rssi);
      a.rssi_sum += o.rssi;
      a.n = a.n < 0xFFFF ? a.n + 1 : a.n;
      if (o.company != 0xFFFF) a.company = o.company;
      if (o.channel) a.channel = o.channel;
    }
  }
}

void report() {
  std::vector<std::pair<uint64_t, Agg>> rows(g_table.begin(), g_table.end());
  const size_t keep = std::min<size_t>(rows.size(), MAX_OBS_PER_REPORT);
  std::partial_sort(rows.begin(), rows.begin() + keep, rows.end(),
                    [](const auto& a, const auto& b) { return a.second.rssi_max > b.second.rssi_max; });
  JsonDocument doc;
  doc["v"] = 1;
  doc["type"] = "rf";
  doc["sensor"] = SENSOR_ID;
  doc["t"] = millis();
  doc["salted"] = g_session_salt;
  doc["drop"] = static_cast<uint32_t>(g_dropped);
  JsonArray obs = doc["obs"].to<JsonArray>();
  char idbuf[17];
  for (size_t i = 0; i < keep; i++) {
    const Agg& a = rows[i].second;
    JsonObject o = obs.add<JsonObject>();
    snprintf(idbuf, sizeof(idbuf), "%016llx", static_cast<unsigned long long>(rows[i].first));
    o["k"] = a.kind == 0 ? "b" : "w";
    o["id"] = idbuf;
    o["r"] = roundf(10.0f * a.rssi_sum / a.n) / 10.0f;
    o["rm"] = a.rssi_max;
    o["n"] = a.n;
    if (a.kind == 0 && a.company != 0xFFFF) o["c"] = a.company;
    if (a.kind == 1) o["ch"] = a.channel;
    o["ra"] = a.random_addr ? 1 : 0;
  }
  serializeJson(doc, Serial);
  Serial.println();
  g_table.clear();
  g_dropped = 0;
}

}  // namespace

void setup() {
  Serial.setRxBufferSize(1024);
  Serial.begin(SERIAL_BAUD);
  g_queue = xQueueCreate(QUEUE_LEN, sizeof(RawObs));
  new_random_salt();

  WiFi.mode(WIFI_STA);  // bật radio nhưng không kết nối AP nào
  WiFi.disconnect();
  wifi_promiscuous_filter_t filter = {};
  filter.filter_mask = WIFI_PROMIS_FILTER_MASK_MGMT;
  esp_wifi_set_promiscuous_filter(&filter);
  esp_wifi_set_promiscuous_rx_cb(&wifi_rx);
  esp_wifi_set_promiscuous(true);
  esp_wifi_set_channel(CHANNELS[0], WIFI_SECOND_CHAN_NONE);

  NimBLEDevice::init("");
  NimBLEScan* scan = NimBLEDevice::getScan();
  scan->setAdvertisedDeviceCallbacks(new AdvCallbacks(), true);  // nhận cả quảng bá lặp (cần RSSI liên tục)
  scan->setActiveScan(false);  // thụ động: không gửi scan request
  scan->setInterval(97);
  scan->setWindow(67);  // nhường thời gian radio cho Wi-Fi (đồng tồn tại phân thời)
  scan->setMaxResults(0);  // không lưu kết quả, chỉ callback
  scan->start(0, nullptr, false);

  send_simple("hello");
}

void loop() {
  const uint32_t now = millis();
  read_commands();
  drain_queue();
  if (now - g_last_hop >= DWELL_MS) {
    g_channel_idx = (g_channel_idx + 1) % (sizeof(CHANNELS) / sizeof(CHANNELS[0]));
    esp_wifi_set_channel(CHANNELS[g_channel_idx], WIFI_SECOND_CHAN_NONE);
    g_last_hop = now;
  }
  if (now - g_last_report >= REPORT_MS) {
    report();
    g_last_report = now;
  }
  delay(2);
}
