/*
 * ทดสอบ HC-SR04 กับ ESP32 (ไม่ใช้ WiFi/MQTT)
 * ขา ระยะตัดสิน และวิธีกรองค่า เหมือน smart_parking_node.ino ทุกอย่าง
 * เปิด Serial Monitor ที่ 115200
 */

// ======== ตั้งค่าให้ตรงกับโปรเจกต์ ========
const char* SLOT_NAME     = "A1";
const int   PIN_TRIG      = 5;
const int   PIN_ECHO      = 18;   // ผ่านตัวต้านทานแบ่งแรงดัน 1k/2k
const int   PIN_LED_GREEN = 25;   // ใส่ -1 ถ้าไม่ใช้
const int   PIN_LED_RED   = 26;   // ใส่ -1 ถ้าไม่ใช้

const float OCCUPIED_THRESHOLD_CM = 30.0;
const int   CONFIRM_READINGS      = 3;
const int   SAMPLES_PER_READ      = 5;
// ==========================================

bool occupied = false;
int pending = 0;
unsigned long okCount = 0, failCount = 0;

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

// วัดหลายครั้ง แสดงค่าดิบทุกครั้ง แล้วคืนค่ากลาง (median)
float readDistance() {
  float v[SAMPLES_PER_READ];
  int n = 0;
  Serial.print("ค่าดิบ: ");
  for (int i = 0; i < SAMPLES_PER_READ; i++) {
    float d = pingOnce();
    if (d > 0) { v[n++] = d; Serial.printf("%6.1f ", d); okCount++; }
    else       { Serial.print("   --- "); failCount++; }
    delay(60);
  }
  if (n == 0) return -1;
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

void setup() {
  Serial.begin(115200);
  delay(500);
  pinMode(PIN_TRIG, OUTPUT);
  pinMode(PIN_ECHO, INPUT);
  if (PIN_LED_GREEN >= 0) pinMode(PIN_LED_GREEN, OUTPUT);
  if (PIN_LED_RED   >= 0) pinMode(PIN_LED_RED, OUTPUT);

  // ทดสอบ LED: แดง 1 วิ แล้วเขียว 1 วิ
  Serial.println("\n=== ทดสอบ HC-SR04 ช่อง " + String(SLOT_NAME) + " ===");
  Serial.println("ทดสอบ LED: แดง -> เขียว");
  if (PIN_LED_RED >= 0)   { digitalWrite(PIN_LED_RED, HIGH);   delay(1000); digitalWrite(PIN_LED_RED, LOW); }
  if (PIN_LED_GREEN >= 0) { digitalWrite(PIN_LED_GREEN, HIGH); delay(1000); digitalWrite(PIN_LED_GREEN, LOW); }
  setLeds();
  Serial.printf("ระยะตัดสิน: < %.0f cm = มีรถ, ต้องยืนยัน %d ครั้งติดกัน\n\n",
                OCCUPIED_THRESHOLD_CM, CONFIRM_READINGS);
}

void loop() {
  float d = readDistance();

  if (d < 0) {
    Serial.println("| อ่านค่าไม่ได้! เช็กสาย TRIG/ECHO, GND ร่วม, วงจรแบ่งแรงดัน");
  } else {
    bool now = d < OCCUPIED_THRESHOLD_CM;
    Serial.printf("| median %6.1f cm -> %s", d, now ? "ใกล้ (มีรถ)" : "ไกล (ว่าง)");
    if (now != occupied) {
      pending++;
      Serial.printf("  [รอยืนยัน %d/%d]", pending, CONFIRM_READINGS);
      if (pending >= CONFIRM_READINGS) {
        occupied = now;
        pending = 0;
        setLeds();
        Serial.printf("\n>>> สถานะเปลี่ยน: ช่อง %s %s", SLOT_NAME, occupied ? "มีรถ 🚗" : "ว่าง ✅");
      }
    } else {
      pending = 0;
    }
    Serial.println();
  }

  // สรุปอัตราการอ่านสำเร็จทุก 20 รอบ
  static int round_ = 0;
  if (++round_ % 20 == 0) {
    unsigned long total = okCount + failCount;
    Serial.printf("--- อ่านสำเร็จ %lu/%lu (%.0f%%) สถานะปัจจุบัน: %s ---\n",
                  okCount, total, 100.0 * okCount / total, occupied ? "มีรถ" : "ว่าง");
  }
  delay(200);
}
