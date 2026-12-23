"""ตั้งค่าระบบ Smart Parking (แก้ไขไฟล์นี้ไฟล์เดียวพอ)"""

# แต่ละช่องจอดใช้ HC-SR04 1 ตัว (หมายเลข GPIO แบบ BCM)
# led_green / led_red ใส่ None ได้ถ้าไม่ใช้ LED
SLOTS = [
    {"name": "A1", "trig": 23, "echo": 24, "led_green": 16, "led_red": 20},
    {"name": "A2", "trig": 17, "echo": 27, "led_green": 12, "led_red": 21},
    {"name": "A3", "trig": 5,  "echo": 6,  "led_green": 13, "led_red": 19},
]

# ถ้าวัดได้ใกล้กว่าค่านี้ (ซม.) ถือว่ามีรถจอด
OCCUPIED_THRESHOLD_CM = 30.0

# ต้องอ่านค่าได้ผลเหมือนเดิมติดกันกี่รอบ ถึงจะเปลี่ยนสถานะ (กันค่ากระโดด)
CONFIRM_READINGS = 3

# จำนวนครั้งที่ยิงคลื่นต่อการวัด 1 ครั้ง (เอาค่ากลาง/median)
SAMPLES_PER_READ = 5

# เวลาพักระหว่างรอบสแกนทั้งลาน (วินาที)
SCAN_INTERVAL_S = 0.5

# พอร์ตของหน้าเว็บ
WEB_PORT = 5000

# True = จำลองค่าเซนเซอร์ (ไว้ทดสอบบนคอมที่ไม่มีบอร์ด)
SIMULATE = False
