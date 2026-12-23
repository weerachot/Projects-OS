/*
 * Smart Parking Gate (ESP32 + HC-SR04 + Servo SG90)
 * ไม้กั้นทางเข้า: เจอรถ -> แจ้ง Pi ผ่าน MQTT -> Pi เช็กว่ามีช่องว่าง -> สั่งเปิด
 * รถพ้นเซนเซอร์แล้ว บอร์ดนี้ปิดไม้กั้นเอง (ไม่ต้องรอ Pi)
 *
 * ไลบรารีที่ต้องลง (Arduino IDE > Library Manager):
 *   - PubSubClient  (by Nick O'Leary)
 *   - ArduinoJson   (by Benoit Blanchon, v7)
 *   - ESP32Servo    (by Kevin Harrington)
 *
 * ติดเซนเซอร์ให้ตรงแนวใต้ไม้กั้น เพื่อให้เห็นรถตลอดเวลาที่รถอยู่ใต้ไม้
 * และให้หันเข้าหาผนังหรือพื้นภายใน 4 เมตร ถ้าไม่มีเสียงสะท้อนกลับ ไม้กั้นจะค้างเปิดเพื่อความปลอดภัย
 */
#include <WiFi.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include <ESP32Servo.h>

// ======== แก้ตรงนี้ ========
const char* WIFI_SSID     = "YOUR_WIFI";
const char* WIFI_PASS     = "YOUR_WIFI_PASSWORD";
const char* MQTT_HOST     = "192.168.1.50";    // IP ของ Raspberry Pi (ดูด้วย hostname -I)
const int   MQTT_PORT     = 1883;
const char* MQTT_USER     = "parking";
const char* MQTT_PASS     = "CHANGE_ME";

const int   PIN_TRIG      = 5;
const int   PIN_ECHO      = 18;   // ผ่านตัวต้านทานแบ่งแรงดัน 1k/2k
const int   PIN_SERVO     = 13;

const int   ANGLE_CLOSED  = 0;    // องศาตอนไม้กั้นลง
const int   ANGLE_OPEN    = 90;   // องศาตอนไม้กั้นขึ้น

const float CAR_THRESHOLD_CM      = 15.0;  // ใกล้กว่านี้ = มีรถที่ไม้กั้น
const int   CONFIRM_READINGS      = 2;     // ต้องได้ผลเดิมกี่ครั้งติดกันจึงเปลี่ยนสถานะ
const int   SAMPLES_PER_READ      = 3;     // วัดกี่ครั้งแล้วเอาค่ากลาง
const unsigned long CLOSE_DELAY_MS = 3000; // รถพ้นแล้วรอกี่ ms จึงปิด
const unsigned long HEARTBEAT_MS   = 10000;
const unsigned long RECONNECT_MS   = 3000;
// ===========================

WiFiClient wifiClient;
PubSubClient mqtt(wifiClient);
Servo servo;

const char* TOPIC_STATE  = "parking/gate/state";
const char* TOPIC_ONLINE = "parking/gate/online";
const char* TOPIC_CMD    = "parking/gate/cmd";

bool car = false;
bool gateOpen = false;
int pending = 0;
float lastDistance = -1;
unsigned long lastPublish = 0;
unsigned long lastReconnect = 0;
unsigned long clearSince = 0;   // เริ่มไม่เห็นรถเมื่อไหร่ (ใช้ตอนไม้กั้นเปิด)

float pingOnce() {
  digitalWrite(PIN_TRIG, LOW);
  delayMicroseconds(2);
  digitalWrite(PIN_TRIG, HIGH);
  delayMicroseconds(10);
  digitalWrite(PIN_TRIG, LOW);
  unsigned long us = pulseIn(PIN_ECHO, HIGH, 30000);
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
  for (int i = 1; i < n; i++) {
    float k = v[i]; int j = i - 1;
    while (j >= 0 && v[j] > k) { v[j + 1] = v[j]; j--; }
    v[j + 1] = k;
  }
  return v[n / 2];
}

void publishState() {
  lastPublish = millis();
  if (!mqtt.connected()) return;
  JsonDocument doc;
  doc["car"] = car;
  doc["gate"] = gateOpen ? "open" : "closed";
  if (lastDistance > 0) doc["distance"] = round(lastDistance * 10) / 10.0;
  else doc["distance"] = nullptr;
  doc["rssi"] = WiFi.RSSI();
  char buf[160];
  size_t len = serializeJson(doc, buf);
  mqtt.publish(TOPIC_STATE, (const uint8_t*)buf, len, true);  // retained
}

void setGate(bool open) {
  gateOpen = open;
  clearSince = millis();
  servo.write(open ? ANGLE_OPEN : ANGLE_CLOSED);
  Serial.printf("ไม้กั้น: %s\n", open ? "เปิด" : "ปิด");
  publishState();
}

void onCommand(char* topic, byte* payload, unsigned int length) {
  // เปิดเฉพาะตอนที่ยังมีรถรออยู่จริง
  if (length == 4 && memcmp(payload, "open", 4) == 0 && car && !gateOpen) setGate(true);
}

// ลองต่อใหม่เป็นระยะโดยไม่วนรอ เพื่อให้ไม้กั้นยังปิดเองได้แม้เน็ตหลุด
void maintainConnection() {
  if (mqtt.connected() || millis() - lastReconnect < RECONNECT_MS) return;
  if (WiFi.status() == WL_CONNECTED) {
    if (mqtt.connect("parking-gate", MQTT_USER, MQTT_PASS, TOPIC_ONLINE, 1, true, "0")) {
      Serial.printf("MQTT OK (IP %s)\n", WiFi.localIP().toString().c_str());
      mqtt.publish(TOPIC_ONLINE, "1", true);
      mqtt.subscribe(TOPIC_CMD, 1);
      publishState();
    } else {
      Serial.printf("MQTT ล้มเหลว (rc=%d)\n", mqtt.state());
    }
  } else {
    Serial.println("WiFi: กำลังเชื่อมต่อ...");
  }
  lastReconnect = millis();
}

void setup() {
  Serial.begin(115200);
  pinMode(PIN_TRIG, OUTPUT);
  pinMode(PIN_ECHO, INPUT);
  servo.setPeriodHertz(50);
  servo.attach(PIN_SERVO, 500, 2400);
  servo.write(ANGLE_CLOSED);

  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  mqtt.setServer(MQTT_HOST, MQTT_PORT);
  mqtt.setCallback(onCommand);
  mqtt.setKeepAlive(15);
  mqtt.setSocketTimeout(2);
}

void loop() {
  maintainConnection();
  mqtt.loop();

  float d = readDistance();
  lastDistance = d;
  bool near = d > 0 && d < CAR_THRESHOLD_CM;

  if (d > 0) {
    if (near != car) {
      if (++pending >= CONFIRM_READINGS) {
        car = near;
        pending = 0;
        Serial.printf("ที่ไม้กั้น: %s (%.1f cm)\n", car ? "มีรถ" : "ไม่มีรถ", d);
        publishState();
      }
    } else {
      pending = 0;
    }
  }

  // นับเวลาปิดใหม่ทุกครั้งที่ยังเห็นรถ หรืออ่านค่าไม่ได้ (ไม่แน่ใจ = ไม่ปิด)
  if (near || car || d < 0) clearSince = millis();
  if (gateOpen && millis() - clearSince >= CLOSE_DELAY_MS) setGate(false);

  if (millis() - lastPublish > HEARTBEAT_MS) publishState();
}
