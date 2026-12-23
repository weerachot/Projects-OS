"""ทดสอบเซนเซอร์ทีละตัว: python3 test_sensor.py  (Ctrl+C เพื่อหยุด)"""
import time

import config
import sensor

sensor.setup()
try:
    while True:
        line = []
        for s in config.SLOTS:
            d = sensor.read_distance(s)
            line.append(f"{s['name']}: {'---' if d is None else f'{d:6.1f} cm'}")
        print(" | ".join(line))
        time.sleep(0.5)
except KeyboardInterrupt:
    pass
finally:
    sensor.cleanup()
