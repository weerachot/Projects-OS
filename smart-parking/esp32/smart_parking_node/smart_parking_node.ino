/*
 * Smart Parking Node (ESP32 + HC-SR04)
 * ESP32 1 ตัวต่อ 1 ช่องจอด: วัดระยะ -> ตัดสินว่ามีรถไหม -> ส่งผ่าน MQTT ไปที่ Pi
 *
 * ไลบรารีที่ต้องลง (Arduino IDE > Library Manager):
 *   - PubSubClient  (by Nick O'Leary)
 *   - ArduinoJson   (by Benoit Blanchon, v7)
 * บอร์ด: ติดตั้ง "esp32 by Espressif Systems" ใน Boards Manager แล้วเลือก "ESP32 Dev Module"
 */
#include <WiFi.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>

// ======== แก้ตรงนี้สำหรับแต่ละบอร์ด ========
const char* SLOT_NAME     = "A1";              // ชื่อช่องจอด ห้ามซ้ำกัน
const char* WIFI_SSID     = "YOUR_WIFI";
const char* WIFI_PASS     = "YOUR_WIFI_PASSWORD";
const char* MQTT_HOST     = "192.168.1.50";    // IP ของ Raspberry Pi (ดูด้วย hostname -I)
const int   MQTT_PORT     = 1883;
const char* MQTT_USER     = "parking";
const char* MQTT_PASS     = "CHANGE_ME";

const int   PIN_TRIG      = 5;
const int   PIN_ECHO      = 18;   // ผ่านตัวต้านทานแบ่งแรงดัน 1k/2k
const int   PIN_LED_GREEN = 25;   // ใส่ -1 ถ้าไม่ใช้
const int   PIN_LED_RED   = 26;   // ใส่ -1 ถ้าไม่ใช้

const float OCCUPIED_THRESHOLD_CM = 30.0;  // ใกล้กว่านี้ = มีรถ
const int   CONFIRM_READINGS      = 3;     // ต้องได้ผลเดิมกี่ครั้งติดกันจึงเปลี่ยนสถานะ
const int   SAMPLES_PER_READ      = 5;     // วัดกี่ครั้งแล้วเอาค่ากลาง
const unsigned long HEARTBEAT_MS  = 10000; // ส่งค่าซ้ำทุกๆ กี่ ms แม้สถานะไม่เปลี่ยน
// ==========================================

WiFiClient wifiClient;
PubSubClient mqtt(wifiClient);

String topicState, topicOnline;
bool occupied = false;
int pending = 0;
float lastDistance = -1;
unsigned long lastPublish = 0;

float pingOnce() {
  digitalWrite(PIN_TRIG, LOW);
  delayMicroseconds(2);
  digitalWrite(PIN_TRIG, HIGH);
  delayMicroseconds(10);
  digitalWrite(PIN_TRIG, LOW);
  unsigned long us = pulseIn(PIN_ECHO, HIGH, 30000);  // หมดเวลา ~5 เมตร
  if (us == 0) return -1;
  float cm = us * 0.0343 / 2.0;
  return (cm >= 2 && cm <= 400) ? cm : -1;
}

float readDistance() {
  float v[SAMPLES_PER_READ];
  int n = 0;
  for (int i = 0; i < SAMPLES_PER_READ; i++) {
    float d = pingOnce();
    if (d > 0) v[n++] = d;
    delay(60);  // รอให้เสียงสะท้อนเก่าหายไป
  }
  if (n == 0) return -1;
  // insertion sort แล้วเอาค่ากลาง (median)
  for (int i = 1; i < n; i++) {
    float k = v[i]; int j = i - 1;
    while (j >= 0 && v[j] > k) { v[j + 1] = v[j]; j--; }
    v[j + 1] = k;
  }
  return v[n / 2];
}

void setLeds() {
  if (PIN_LED_GREEN >= 0) digitalWrite(PIN_LED_GREEN, occupied ? LOW : HIGH);
  if (PIN_LED_RED   >= 0) digitalWrite(PIN_LED_RED,   occupied ? HIGH : LOW);
}

void publishState() {
  JsonDocument doc;
  doc["slot"] = SLOT_NAME;
  doc["occupied"] = occupied;
  if (lastDistance > 0) doc["distance"] = round(lastDistance * 10) / 10.0;
  else doc["distance"] = nullptr;
  doc["rssi"] = WiFi.RSSI();
  char buf[160];
  size_t len = serializeJson(doc, buf);
  mqtt.publish(topicState.c_str(), (const uint8_t*)buf, len, true);  // retained
  lastPublish = millis();
}

void connectWiFi() {
  if (WiFi.status() == WL_CONNECTED) return;
  Serial.printf("WiFi: กำลังเชื่อมต่อ %s", WIFI_SSID);
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  while (WiFi.status() != WL_CONNECTED) { delay(500); Serial.print("."); }
  Serial.printf("\nWiFi OK, IP: %s\n", WiFi.localIP().toString().c_str());
}

void connectMqtt() {
  while (!mqtt.connected()) {
    connectWiFi();
    String clientId = String("parking-") + SLOT_NAME;
    Serial.printf("MQTT: กำลังเชื่อมต่อ %s:%d ... ", MQTT_HOST, MQTT_PORT);
    // Last Will: ถ้าบอร์ดหลุด broker จะประกาศ online = 0 ให้เอง
    if (mqtt.connect(clientId.c_str(), MQTT_USER, MQTT_PASS,
                     topicOnline.c_str(), 1, true, "0")) {
      Serial.println("OK");
      mqtt.publish(topicOnline.c_str(), "1", true);
      publishState();
    } else {
      Serial.printf("ล้มเหลว (rc=%d) ลองใหม่ใน 3 วินาที\n", mqtt.state());
      delay(3000);
    }
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(PIN_TRIG, OUTPUT);
  pinMode(PIN_ECHO, INPUT);
  if (PIN_LED_GREEN >= 0) pinMode(PIN_LED_GREEN, OUTPUT);
  if (PIN_LED_RED   >= 0) pinMode(PIN_LED_RED, OUTPUT);
  setLeds();

  topicState  = String("parking/slots/") + SLOT_NAME + "/state";
  topicOnline = String("parking/slots/") + SLOT_NAME + "/online";

  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setKeepAlive(15);
  connectMqtt();
}

void loop() {
  if (!mqtt.connected()) connectMqtt();
  mqtt.loop();

  float d = readDistance();
  lastDistance = d;
  if (d > 0) {
    bool now = d < OCCUPIED_THRESHOLD_CM;
    if (now != occupied) {
      if (++pending >= CONFIRM_READINGS) {
        occupied = now;
        pending = 0;
        setLeds();
        Serial.printf("ช่อง %s: %s (%.1f cm)\n", SLOT_NAME, occupied ? "มีรถ" : "ว่าง", d);
        publishState();
      }
    } else {
      pending = 0;
    }
  }
  if (millis() - lastPublish > HEARTBEAT_MS) publishState();
  delay(200);
}
