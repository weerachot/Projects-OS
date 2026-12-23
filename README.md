# mini Smart Parking System
ระบบลานจอดรถ 4 ช่อง (A1–A4) ใช้ ESP32 + HC-SR04 + MQTT บน Raspberry Pi 3 เก็บข้อมูลใน SQLite

```
 [ช่อง A1] [ช่อง A2] [ช่อง A3] [ช่อง A4]        [ไม้กั้นทางเข้า]
  HC-SR04 + ESP32 + LED (ช่องละ 1 ชุด)      HC-SR04 + ESP32 + Servo
        │ สถานะช่องจอด                       │ มีรถรอ   ▲ คำสั่งเปิด
        └───────────────┬────────────────────┘          │
                        ▼        WiFi / MQTT             │
        Raspberry Pi 3  ├────────────────────────────────┘
        ├─ Mosquitto (MQTT broker, พอร์ต 1883)
        └─ Flask app ──► SQLite (pi/parking.db)
                    └──► หน้าเว็บ http://<IP Pi>:5000
```

## ทำงานตามวัตถุประสงค์อย่างไร
| วัตถุประสงค์ | วิธีทำงาน | ไฟล์หลัก |
|---|---|---|
| 1. ตรวจจับสถานะช่องจอด | ESP32 วัดระยะ 5 ครั้งใช้ค่ากลาง ใกล้กว่า 30 ซม. 3 รอบติดกัน = มีรถ | `esp32/smart_parking_node/` |
| 2. บันทึกเวลาเข้า-ออก | สถานะเปลี่ยนเป็นมีรถ = เวลาเข้า, กลับเป็นว่าง = เวลาออก เก็บเป็นรอบการจอดใน SQLite ดูได้ที่หน้า `/history` | `pi/database.py` |
| 3. ไม้กั้นอัตโนมัติ | มีรถที่ไม้กั้นและมีช่องว่าง Pi สั่งเปิด รถพ้นแล้ว 3 วินาที ESP32 ปิดเอง ไม่มีช่องว่าง = ไม่เปิด | `esp32/gate_node/`, `pi/app.py` |
| 4. แสดงสถานะ Real time ผ่าน Web | หน้าเว็บดึงสถานะช่องจอดและไม้กั้นทุก 2 วินาที | `pi/templates/` |

## โครงสร้างไฟล์
| โฟลเดอร์ | ใช้ทำอะไร |
|---|---|
| `esp32/smart_parking_node/` | โค้ด ESP32 ประจำช่องจอด |
| `esp32/gate_node/` | โค้ด ESP32 ประจำไม้กั้น |
| `esp32/sensor_test/` | ทดสอบเซนเซอร์อย่างเดียว ไม่ใช้ WiFi/MQTT |
| `mosquitto/parking.conf` | ไฟล์ตั้งค่า Mosquitto |
| `pi/` | แอป Flask, ฐานข้อมูล SQLite และตัวจำลอง (รายละเอียดใน [pi/README.md](pi/README.md)) |
| `old-direct-gpio/` | เวอร์ชันแรก (ต่อ HC-SR04 ตรงเข้า Pi) เก็บไว้เผื่อใช้ |

## MQTT Topics
| Topic | ทิศทาง | ข้อมูล | Retained |
|---|---|---|---|
| `parking/slots/<ช่อง>/state` | ESP32 → Pi | `{"slot":"A1","occupied":true,"distance":21.4,"rssi":-60}` | ✅ |
| `parking/slots/<ช่อง>/online` | ESP32 → Pi | `1` = ออนไลน์, `0` = หลุด (ส่งอัตโนมัติด้วย Last Will) | ✅ |
| `parking/gate/state` | ESP32 → Pi | `{"car":true,"gate":"closed","distance":8.2,"rssi":-60}` | ✅ |
| `parking/gate/online` | ESP32 → Pi | `1` / `0` เหมือนช่องจอด | ✅ |
| `parking/gate/cmd` | Pi → ESP32 | `open` | ❌ |

ESP32 ส่งทันทีเมื่อสถานะเปลี่ยน และส่งซ้ำทุก 10 วินาที (heartbeat) ถ้าเงียบเกิน 30 วินาที หน้าเว็บจะขึ้นว่าออฟไลน์

---

## 1. อุปกรณ์
**ต่อ 1 ช่องจอด (ทั้งหมด 4 ชุด)**

| อุปกรณ์ | จำนวน |
|---|---|
| ESP32 DevKit (เช่น ESP32-WROOM-32) + สาย USB | 1 |
| HC-SR04 | 1 |
| ตัวต้านทาน 1kΩ + 2kΩ | อย่างละ 1 |
| LED เขียว + แดง + ตัวต้านทาน 220Ω (ไม่บังคับ) | อย่างละ 1 |
| แหล่งจ่ายไฟ 5V (อะแดปเตอร์ USB / พาวเวอร์แบงก์) | 1 |

**ไม้กั้นทางเข้า (1 ชุด):** ESP32, HC-SR04, ตัวต้านทาน 1kΩ + 2kΩ และ Servo SG90

**ส่วนกลาง:** Raspberry Pi 3 จำนวน 1 ตัว ต่อ WiFi วงเดียวกับ ESP32

## 2. ต่อวงจร
### ช่องจอด

> ⚠️ ESP32 รับไฟที่ขาได้แค่ **3.3V** แต่ ECHO ของ HC-SR04 ส่งออกมา **5V** ต้องแบ่งแรงดันเหมือนเดิม
> (หรือใช้รุ่น **HC-SR04P / RCWL-1601** ที่ทำงานที่ 3.3V ได้ ต่อ VCC เข้า 3V3 แล้วต่อ ECHO ตรงได้เลย)

```
HC-SR04 VCC  ─────────────── VIN / 5V ของ ESP32 (ไฟจาก USB)
HC-SR04 GND  ─────────────── GND
HC-SR04 TRIG ─────────────── GPIO5
HC-SR04 ECHO ──[ 1kΩ ]──┬─── GPIO18
                     [ 2kΩ ]
                        │
                       GND
LED เขียว: GPIO25 ──[220Ω]── LED ── GND
LED แดง : GPIO26 ──[220Ω]── LED ── GND
```

### ไม้กั้น
ต่อ HC-SR04 เหมือนช่องจอดทุกอย่าง (TRIG GPIO5, ECHO GPIO18 ผ่านตัวแบ่งแรงดัน) แล้วเพิ่ม servo:
```
Servo สีแดง  (VCC)    ─── 5V (ถ้าบอร์ดรีเซ็ตตอนไม้กั้นขยับ ให้แยกแหล่งจ่าย 5V)
Servo สีน้ำตาล (GND)   ─── GND (ต้องร่วมกับ GND ของ ESP32 เสมอ)
Servo สีส้ม  (สัญญาณ)  ─── GPIO13
```
- ติดเซนเซอร์ให้**ตรงแนวใต้ไม้กั้น** เพื่อให้เห็นรถตลอดที่รถอยู่ใต้ไม้ ไม่งั้นไม้กั้นอาจปิดใส่รถ
- หันเซนเซอร์เข้าหาผนังหรือพื้นภายใน 4 เมตร ถ้าไม่มีเสียงสะท้อนกลับ ไม้กั้นที่เปิดอยู่จะค้างเปิดเพื่อความปลอดภัย

## 3. ตั้งค่า Mosquitto บน Raspberry Pi

```bash
sudo apt update
sudo apt install -y mosquitto mosquitto-clients

# สร้างผู้ใช้ชื่อ parking (จะถามให้ตั้งรหัสผ่าน)
sudo mosquitto_passwd -c /etc/mosquitto/passwd parking
sudo chown mosquitto:mosquitto /etc/mosquitto/passwd
sudo chmod 600 /etc/mosquitto/passwd

# ใส่ไฟล์ตั้งค่า (เปิดพอร์ต 1883 ให้ ESP32 ในวง LAN เข้ามาได้ + บังคับใช้รหัสผ่าน)
sudo cp mosquitto/parking.conf /etc/mosquitto/conf.d/
sudo systemctl enable mosquitto
sudo systemctl restart mosquitto
sudo systemctl status mosquitto     # ต้องขึ้น active (running)

hostname -I                          # จด IP ของ Pi ไว้ใส่ใน ESP32
```

ทดสอบ broker (เปิด 2 หน้าต่าง terminal):
```bash
# หน้าต่าง 1: ดูทุกข้อความ
mosquitto_sub -h localhost -u parking -P <รหัสผ่าน> -t 'parking/#' -v
# หน้าต่าง 2: ส่งข้อความลอง
mosquitto_pub -h localhost -u parking -P <รหัสผ่าน> -t parking/test -m hello
```

> 💡 ตั้ง IP ของ Pi ให้คงที่ (DHCP reservation ในเราเตอร์) ไม่งั้นถ้า IP เปลี่ยน ESP32 จะหา broker ไม่เจอ

## 4. ติดตั้งแอปหน้าเว็บบน Pi

```bash
# คัดลอกโฟลเดอร์ smart-parking ไปไว้ที่ /home/ubuntu/smart-parking
cd ~/smart-parking/pi
sudo apt install -y python3-venv
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
nano config.py                       # แก้ MQTT_PASS ให้ตรงกับที่ตั้งไว้
python3 app.py
```
เปิด `http://<IP ของ Pi>:5000` จากมือถือหรือคอม ไฟล์ฐานข้อมูล `parking.db` จะถูกสร้างให้เอง ไม่ต้องติดตั้งอะไรเพิ่ม

**ทดสอบก่อนมี ESP32:** เปิดอีกหน้าต่างแล้วรัน
```bash
cd ~/smart-parking/pi && source venv/bin/activate
python3 sim_esp32.py
```
จะจำลองทั้ง 4 ช่องและไม้กั้น: รถมาถึง ไม้กั้นเปิด รถเข้าจอด แล้วออกภายใน 20–60 วินาที กด Ctrl+C แล้วทุกอย่างจะกลายเป็นออฟไลน์
ข้อมูลจำลองถูกบันทึกลงฐานข้อมูลด้วย ก่อนใช้งานจริงให้หยุดโปรแกรมแล้วลบด้วย `rm parking.db*`

ให้รันเองตอนเปิดเครื่อง (ไฟล์ service ตั้งไว้สำหรับผู้ใช้ `ubuntu` ถ้าใช้ชื่ออื่นให้แก้ `User` และ path ในไฟล์ก่อน):
```bash
sudo cp smart-parking.service /etc/systemd/system/
sudo systemctl enable --now smart-parking
journalctl -u smart-parking -f
```

## 5. อัปโหลดโค้ดลง ESP32 (Arduino IDE)

### ทดสอบเซนเซอร์ก่อน (แนะนำ)
อัปโหลด `esp32/sensor_test/sensor_test.ino` ก่อน (ไม่ต้องใช้ WiFi/MQTT และไม่ต้องลงไลบรารีเพิ่ม)
ขาและระยะตัดสินเหมือนโค้ดจริง Serial Monitor (115200) จะแสดงค่าดิบ 5 ครั้ง, ค่ากลาง และสถานะมีรถ/ว่าง
เอามือหรือกล่องบังหน้าเซนเซอร์ใกล้กว่า 30 ซม. ไฟต้องเปลี่ยนเป็นแดงภายใน ~2 วินาที

### ช่องจอด

1. **File > Preferences > Additional boards manager URLs** ใส่
   `https://espressif.github.io/arduino-esp32/package_esp32_index.json`
2. **Tools > Board > Boards Manager** ค้น `esp32` แล้วติดตั้ง *esp32 by Espressif Systems*
3. **Library Manager** ติดตั้ง `PubSubClient` (Nick O'Leary) และ `ArduinoJson` (Benoit Blanchon, v7)
4. เปิด `esp32/smart_parking_node/smart_parking_node.ino` แก้ส่วนบนสุด:
   - `SLOT_NAME` ชื่อช่อง (A1, A2, ... ห้ามซ้ำ)
   - `WIFI_SSID`, `WIFI_PASS` (ESP32 ใช้ได้แค่ WiFi **2.4 GHz**)
   - `MQTT_HOST` = IP ของ Pi, `MQTT_PASS` = รหัสผ่านที่ตั้งไว้
   - `OCCUPIED_THRESHOLD_CM` ระยะที่ถือว่ามีรถ (โมเดลบนโต๊ะใช้ 30 ซม., ติดเพดานจริงสูง 2 ม. ใช้ราว 120)
5. **Tools > Board** เลือก *ESP32 Dev Module* เลือกพอร์ต แล้วกด Upload
   (ถ้าค้างที่ `Connecting....` ให้กดปุ่ม **BOOT** บนบอร์ดค้างไว้จนเริ่มอัปโหลด)
6. เปิด **Serial Monitor** ที่ 115200 ต้องเห็น `WiFi OK` และ `MQTT ... OK`

ทำซ้ำกับ ESP32 ตัวอื่น เปลี่ยนแค่ `SLOT_NAME` เป็น A2, A3, A4 (ช่องชื่ออื่นต้องเพิ่มใน `EXPECTED_SLOTS` ของ `pi/config.py` ก่อน)

### ไม้กั้น
1. ติดตั้งไลบรารีเพิ่มอีกตัว: `ESP32Servo` (Kevin Harrington)
2. เปิด `esp32/gate_node/gate_node.ino` แก้ `WIFI_*`, `MQTT_HOST`, `MQTT_PASS`
3. ปรับ `ANGLE_CLOSED` / `ANGLE_OPEN` ให้ตรงกับการติดตั้ง servo และ `CAR_THRESHOLD_CM` ให้ตรงกับความกว้างทางเข้า
4. Upload แล้วลองเอามือบังเซนเซอร์ ถ้ามีช่องว่างไม้กั้นต้องเปิด และปิดหลังเอามือออกประมาณ 3 วินาที

## 6. แก้ปัญหาที่พบบ่อย
| อาการ | วิธีแก้ |
|---|---|
| ESP32 ขึ้น `rc=5` | ชื่อผู้ใช้/รหัสผ่าน MQTT ผิด |
| ESP32 ขึ้น `rc=-2` | เข้าถึง Pi ไม่ได้: เช็ก IP, เช็กว่ามีไฟล์ `parking.conf` (ไม่งั้น Mosquitto รับแค่ localhost), firewall |
| WiFi ต่อไม่ติด | ESP32 รองรับแค่ 2.4 GHz, เช็กชื่อ/รหัส WiFi |
| Mosquitto ไม่ยอมเริ่ม `Unable to open pwfile` | รัน `sudo chown mosquitto:mosquitto /etc/mosquitto/passwd` |
| หน้าเว็บขึ้น "ออฟไลน์" ทั้งที่บอร์ดเปิดอยู่ | ดู Serial Monitor, ลอง `mosquitto_sub ... -t 'parking/#' -v` ว่ามีข้อความเข้าไหม |
| ไม้กั้นไม่เปิด | ต้องมีช่องที่ออนไลน์และว่างอย่างน้อย 1 ช่อง ดูเหตุผลที่หน้าแรกหรือหน้า `/history` |
| ไม้กั้นไม่ปิด | เซนเซอร์ยังเห็นรถ หรืออ่านระยะไม่ได้ ดู Serial Monitor และทิศที่เซนเซอร์หันไป |
| ระยะเป็น null / ค่ากระโดด | เช็กสาย ECHO และวงจรแบ่งแรงดัน, ตั้งเซนเซอร์ให้ตรง ไม่เอียง |

## ต่อยอดได้
- จอ LCD / ป้าย LED ที่ทางเข้า subscribe topic เดียวกันแสดงจำนวนช่องว่าง
- Node-RED หรือ Home Assistant ต่อเข้า Mosquitto ตัวเดียวกันได้ทันที
- แจ้งเตือน LINE / Telegram เมื่อที่จอดเต็ม
- ESP32 deep sleep + แบตเตอรี่ สำหรับช่องที่ไม่มีปลั๊กไฟ
