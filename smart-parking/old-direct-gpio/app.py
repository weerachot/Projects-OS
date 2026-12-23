"""Smart Parking: สแกนเซนเซอร์เบื้องหลัง + เว็บแดชบอร์ด (Flask)"""
import threading
import time
from datetime import datetime

from flask import Flask, jsonify, render_template

import config
import sensor

app = Flask(__name__)
lock = threading.Lock()
state = {
    s["name"]: {"name": s["name"], "occupied": False, "distance": None,
                "since": datetime.now().isoformat(timespec="seconds")}
    for s in config.SLOTS
}
_pending = {s["name"]: 0 for s in config.SLOTS}


def scan_loop():
    while True:
        # อ่านทีละตัว ไม่ยิงพร้อมกัน เพื่อไม่ให้คลื่นของตัวข้างๆ รบกวน
        for slot in config.SLOTS:
            name = slot["name"]
            dist = sensor.read_distance(slot)
            with lock:
                st = state[name]
                st["distance"] = None if dist is None else round(dist, 1)
                if dist is None:
                    continue  # อ่านไม่ได้ ใช้สถานะเดิม
                now_occupied = dist < config.OCCUPIED_THRESHOLD_CM
                if now_occupied != st["occupied"]:
                    _pending[name] += 1
                    if _pending[name] >= config.CONFIRM_READINGS:
                        st["occupied"] = now_occupied
                        st["since"] = datetime.now().isoformat(timespec="seconds")
                        _pending[name] = 0
                        print(f"[{st['since']}] ช่อง {name}: "
                              f"{'มีรถ' if now_occupied else 'ว่าง'} ({dist:.1f} cm)")
                else:
                    _pending[name] = 0
                sensor.set_leds(slot, st["occupied"])
        time.sleep(config.SCAN_INTERVAL_S)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/status")
def status():
    with lock:
        slots = [dict(v) for v in state.values()]
    free = sum(not s["occupied"] for s in slots)
    return jsonify(total=len(slots), free=free, slots=slots,
                   updated=datetime.now().isoformat(timespec="seconds"))


if __name__ == "__main__":
    sensor.setup()
    threading.Thread(target=scan_loop, daemon=True).start()
    try:
        app.run(host="0.0.0.0", port=config.WEB_PORT)
    finally:
        sensor.cleanup()
