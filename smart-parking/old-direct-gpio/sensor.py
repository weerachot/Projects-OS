"""อ่านระยะจาก HC-SR04 ด้วย RPi.GPIO"""
import random
import statistics
import time

import config

if not config.SIMULATE:
    import RPi.GPIO as GPIO

SPEED_OF_SOUND_CM_S = 34300
TIMEOUT_S = 0.03  # ~5 เมตร ถ้าเกินนี้ถือว่าไม่มีเสียงสะท้อน


def setup():
    if config.SIMULATE:
        return
    GPIO.setmode(GPIO.BCM)
    GPIO.setwarnings(False)
    for s in config.SLOTS:
        GPIO.setup(s["trig"], GPIO.OUT, initial=GPIO.LOW)
        GPIO.setup(s["echo"], GPIO.IN)
        for pin in (s.get("led_green"), s.get("led_red")):
            if pin is not None:
                GPIO.setup(pin, GPIO.OUT, initial=GPIO.LOW)
    time.sleep(0.5)  # ให้เซนเซอร์นิ่งก่อนเริ่มวัด


def _ping(trig, echo):
    """ยิงคลื่น 1 ครั้ง คืนค่าระยะ (ซม.) หรือ None ถ้าหมดเวลา"""
    GPIO.output(trig, GPIO.HIGH)
    time.sleep(0.00001)  # พัลส์ 10 ไมโครวินาที
    GPIO.output(trig, GPIO.LOW)

    deadline = time.perf_counter() + TIMEOUT_S
    while GPIO.input(echo) == 0:
        if time.perf_counter() > deadline:
            return None
    start = time.perf_counter()

    deadline = start + TIMEOUT_S
    while GPIO.input(echo) == 1:
        if time.perf_counter() > deadline:
            return None
    end = time.perf_counter()

    return (end - start) * SPEED_OF_SOUND_CM_S / 2


def read_distance(slot):
    """วัดหลายครั้งแล้วเอาค่ากลาง เพื่อตัดค่าผิดปกติ"""
    if config.SIMULATE:
        return random.choice([random.uniform(5, 25), random.uniform(80, 200)])

    values = []
    for _ in range(config.SAMPLES_PER_READ):
        d = _ping(slot["trig"], slot["echo"])
        if d is not None and 2 <= d <= 400:  # ช่วงที่ HC-SR04 วัดได้จริง
            values.append(d)
        time.sleep(0.06)  # เว้นระยะให้เสียงสะท้อนเก่าหายไป
    return statistics.median(values) if values else None


def set_leds(slot, occupied):
    if config.SIMULATE:
        return
    g, r = slot.get("led_green"), slot.get("led_red")
    if g is not None:
        GPIO.output(g, GPIO.LOW if occupied else GPIO.HIGH)
    if r is not None:
        GPIO.output(r, GPIO.HIGH if occupied else GPIO.LOW)


def cleanup():
    if not config.SIMULATE:
        GPIO.cleanup()
