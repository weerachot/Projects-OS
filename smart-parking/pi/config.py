"""ตั้งค่าฝั่ง Raspberry Pi (MQTT -> SQLite + หน้าเว็บ + ไม้กั้น)"""
import os

MQTT_HOST = "localhost"   # Mosquitto รันบน Pi ตัวนี้เอง
MQTT_PORT = 1883
MQTT_USER = "parking"
MQTT_PASS = "t11srn1357os"   # ต้องตรงกับที่ตั้งด้วย mosquitto_passwd

TOPIC_PREFIX = "parking/slots"
GATE_TOPIC = "parking/gate"

# ลานจอดรถมีทั้งหมด 4 ช่อง
EXPECTED_SLOTS = ["A1", "A2", "A3", "A4"]

# ถ้าไม่ได้ข้อมูลจากช่องไหนเกินกี่วินาที ให้ถือว่าออฟไลน์ (ESP32 ส่ง heartbeat ทุก 10 วิ)
STALE_AFTER_S = 30

# ส่งคำสั่งเปิดไม้กั้นซ้ำได้เร็วสุดทุกกี่วินาที (กันส่งรัวระหว่างรอไม้กั้นตอบ)
GATE_RETRY_S = 3

# ไฟล์ฐานข้อมูล SQLite (สร้างให้เองตอนเริ่มโปรแกรม)
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "parking.db")

# ถ้าสถานะไม่เปลี่ยน ให้เก็บประวัติซ้ำทุกกี่วินาที (ใช้ทำกราฟ ลดการเขียน SD card)
HISTORY_INTERVAL_S = 60

WEB_PORT = 5000
