"""Smart Parking: รับสถานะ MQTT, บันทึกลง SQLite, สั่งไม้กั้น และให้บริการแดชบอร์ด"""
import json
import logging
import math
import signal
import sqlite3
import sys
import threading
import time
from datetime import datetime, timedelta, timezone

import paho.mqtt.client as mqtt
from flask import Flask, jsonify, render_template, request

import config
import database

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

app = Flask(__name__)
lock = threading.Lock()
slots = {}
initial_since = {}  # เวลาเข้าของรถที่จอดค้างอยู่ตอนเริ่มโปรแกรม
gate = {
    "position": None,      # "open" / "closed" ตามที่ ESP32 รายงาน
    "car": False,          # มีรถอยู่ที่ไม้กั้น
    "distance": None,
    "online": False,
    "full": False,         # รถคันที่รออยู่เข้าไม่ได้เพราะลานเต็ม
    "last_seen": 0.0,
    "last_command": 0.0,
}


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _slot(name):
    if name not in slots:
        slots[name] = {
            "name": name,
            "occupied": None,
            "distance": None,
            "rssi": None,
            "online": False,
            "since": None,
            "last_seen": 0.0,
        }
    return slots[name]


with lock:
    for slot_name in config.EXPECTED_SLOTS:
        _slot(slot_name)


def _parse_state(payload):
    data = json.loads(payload)
    if not isinstance(data, dict):
        raise ValueError("state must be a JSON object")
    occupied = data.get("occupied")
    if isinstance(occupied, bool):
        pass
    elif isinstance(occupied, int) and occupied in (0, 1):
        occupied = bool(occupied)
    else:
        raise ValueError("occupied must be a JSON boolean or 0/1")

    distance = data.get("distance")
    if distance is not None:
        if isinstance(distance, bool) or not isinstance(distance, (int, float)):
            raise ValueError("distance must be a finite number")
        try:
            if not math.isfinite(float(distance)):
                raise ValueError("distance must be a finite number")
        except OverflowError as exc:
            raise ValueError("distance must be a finite number") from exc

    rssi = data.get("rssi")
    if rssi is not None:
        if (
            isinstance(rssi, bool)
            or not isinstance(rssi, int)
            or not -(2 ** 31) <= rssi < 2 ** 31
        ):
            raise ValueError("rssi must be a 32-bit integer")

    return {
        "occupied": occupied,
        "distance": distance,
        "rssi": rssi,
    }


def _is_online(item):
    return item["online"] and time.time() - item["last_seen"] < config.STALE_AFTER_S


def _free_count():
    """จำนวนช่องว่างที่ยืนยันได้ (ช่องออฟไลน์ไม่นับว่าว่าง) ต้องถือ lock อยู่"""
    return sum(1 for s in slots.values() if _is_online(s) and s["occupied"] is False)


def _update_gate(client):
    """ตัดสินใจเปิดไม้กั้น: มีรถรอ + ไม้กั้นปิดอยู่ + มีช่องว่าง ต้องถือ lock อยู่

    ไม้กั้นปิดเองที่ ESP32 เมื่อรถพ้นเซนเซอร์แล้ว Pi จึงส่งแค่คำสั่งเปิด
    """
    if not (_is_online(gate) and gate["car"] and gate["position"] == "closed"):
        gate["full"] = False
        return
    free = _free_count()
    if free == 0:
        if not gate["full"]:
            gate["full"] = True
            logger.info("ไม้กั้น: มีรถรอ แต่ไม่มีช่องว่าง")
            database.save_gate_event("denied", 0, _now())
        return
    gate["full"] = False
    if time.time() - gate["last_command"] >= config.GATE_RETRY_S:
        gate["last_command"] = time.time()
        # ไม่ใช้ retain เพื่อไม่ให้ไม้กั้นเปิดเองจากคำสั่งเก่าตอนต่อใหม่
        client.publish(f"{config.GATE_TOPIC}/cmd", "open", qos=1)
        logger.info("ไม้กั้น: สั่งเปิด (ว่าง %d ช่อง)", free)


def on_connect(client, userdata, flags, reason_code, properties):
    if reason_code.is_failure:
        logger.error("เชื่อมต่อ MQTT ไม่ได้: %s", reason_code)
        return
    logger.info("เชื่อมต่อ MQTT แล้ว")
    client.subscribe(f"{config.TOPIC_PREFIX}/+/state", qos=1)
    client.subscribe(f"{config.TOPIC_PREFIX}/+/online", qos=1)
    client.subscribe(f"{config.GATE_TOPIC}/state", qos=1)
    client.subscribe(f"{config.GATE_TOPIC}/online", qos=1)


def _on_gate_message(client, kind, payload, retained):
    if kind == "online":
        with lock:
            gate["online"] = payload == "1"
            if gate["online"]:
                gate["last_seen"] = time.time()
        logger.info("ไม้กั้น: %s", "ออนไลน์" if payload == "1" else "ออฟไลน์")
        return

    try:
        data = json.loads(payload)
        if (not isinstance(data, dict) or not isinstance(data.get("car"), bool)
                or data.get("gate") not in ("open", "closed")):
            raise ValueError("ต้องมี car (true/false) และ gate (open/closed)")
    except ValueError as exc:
        logger.warning("ข้อมูลไม้กั้นไม่ถูกต้อง: %s", exc)
        return
    if retained:  # ข้อมูลเก่าที่ broker เก็บไว้ ห้ามใช้สั่งไม้กั้น
        return

    with lock:
        gate["online"] = True
        gate["last_seen"] = time.time()
        gate["car"] = data["car"]
        gate["distance"] = data.get("distance")
        previous, gate["position"] = gate["position"], data["gate"]
        if previous is not None and previous != data["gate"]:
            event = "opened" if data["gate"] == "open" else "closed"
            logger.info("ไม้กั้น: %s", "เปิดแล้ว" if event == "opened" else "ปิดแล้ว")
            database.save_gate_event(event, _free_count(), _now())
        _update_gate(client)


def on_message(client, userdata, msg):
    if msg.topic.startswith(config.GATE_TOPIC + "/"):
        _on_gate_message(client, msg.topic.rsplit("/", 1)[-1],
                         msg.payload.decode(errors="replace").strip(), msg.retain)
        return

    parts = msg.topic.split("/")
    prefix_parts = config.TOPIC_PREFIX.split("/")
    if len(parts) != len(prefix_parts) + 2 or parts[:len(prefix_parts)] != prefix_parts:
        return

    name, kind = parts[-2], parts[-1]
    if name not in config.EXPECTED_SLOTS:
        logger.warning("ละเว้นข้อความจากช่องที่ไม่ได้กำหนด: %s", name)
        return

    payload = msg.payload.decode(errors="replace").strip()
    history_record = None
    with lock:
        slot = _slot(name)
        if kind == "online":
            slot["online"] = payload == "1"
            if slot["online"]:
                slot["last_seen"] = time.time()
            logger.info("ช่อง %s: %s", name, "ออนไลน์" if slot["online"] else "ออฟไลน์")
        elif kind == "state":
            try:
                data = _parse_state(payload)
            except (json.JSONDecodeError, ValueError) as exc:
                logger.warning("ข้อมูลสถานะไม่ถูกต้องจาก %s: %s", msg.topic, exc)
                return

            if data["occupied"] != slot["occupied"]:
                # เพิ่งเริ่มโปรแกรมแต่รถจอดอยู่ก่อนแล้ว: ใช้เวลาเข้าจากฐานข้อมูล
                restored = initial_since.pop(name, None)
                first = slot["occupied"] is None
                slot["since"] = (restored if first and data["occupied"] else None) or _now()
                logger.info(
                    "ช่อง %s: %s",
                    name,
                    "มีรถ" if data["occupied"] else "ว่าง",
                )
            slot["occupied"] = data["occupied"]
            slot["distance"] = data["distance"]
            slot["rssi"] = data["rssi"]

            if not msg.retain:
                slot["last_seen"] = time.time()
                slot["online"] = True
                history_record = {
                    "slot_name": name,
                    "occupied": data["occupied"],
                    "distance": data["distance"],
                    "rssi": data["rssi"],
                    "recorded_at": _now(),
                }
                # ช่องเพิ่งว่างอาจทำให้รถที่รออยู่เข้าได้
                _update_gate(client)

    if history_record is not None:
        database.save_state(history_record)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/analysis")
def analysis():
    return render_template("analysis.html")


@app.route("/history")
def history_page():
    return render_template("history.html")


@app.route("/api/status")
def status():
    with lock:
        out = []
        for slot in sorted(slots.values(), key=lambda item: item["name"]):
            item = {key: value for key, value in slot.items() if key != "last_seen"}
            item["online"] = _is_online(slot)
            out.append(item)
        gate_out = {key: gate[key] for key in ("position", "car", "distance", "full")}
        gate_out["online"] = _is_online(gate)
    free = sum(1 for item in out if item["online"] and item["occupied"] is False)
    online = sum(1 for item in out if item["online"])
    return jsonify(
        total=len(out),
        online=online,
        free=free,
        slots=out,
        gate=gate_out,
        updated=_now(),
    )


@app.route("/api/analysis")
def analysis_data():
    days = request.args.get("days", default=7, type=int)
    if days not in (1, 7, 30):
        return jsonify(error="days ต้องเป็น 1, 7 หรือ 30"), 400

    end = datetime.now(timezone.utc)
    start = end - timedelta(days=days)
    # รูปแบบเดียวกับที่เก็บในฐานข้อมูล จึงเทียบเป็นข้อความได้ตรง
    start_s, end_s = (t.isoformat(timespec="seconds") for t in (start, end))
    timeline = database.timeline(start_s, end_s)
    by_slot = database.by_slot(start_s, end_s)

    return jsonify(
        days=days,
        start=start_s,
        end=end_s,
        timeline=timeline,
        slots=by_slot,
    )


@app.route("/api/history")
def history_data():
    """เวลาเข้า-ออกของรถ และเหตุการณ์ที่ไม้กั้น (ล่าสุดก่อน)"""
    limit = min(max(request.args.get("limit", default=100, type=int), 1), 1000)
    return jsonify(sessions=database.sessions(limit), gate=database.gate_events(limit))


@app.errorhandler(sqlite3.Error)
def database_error(exc):
    logger.error("อ่านฐานข้อมูลไม่สำเร็จ: %s", exc)
    return jsonify(error="อ่านฐานข้อมูลไม่สำเร็จ"), 500


def start_mqtt():
    client = mqtt.Client(
        mqtt.CallbackAPIVersion.VERSION2, client_id="parking-dashboard"
    )
    client.username_pw_set(config.MQTT_USER, config.MQTT_PASS)
    client.on_connect = on_connect
    client.on_message = on_message
    client.reconnect_delay_set(1, 30)
    client.connect_async(config.MQTT_HOST, config.MQTT_PORT, keepalive=30)
    client.loop_start()
    return client


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))  # systemd สั่งหยุด
    database.start()
    initial_since.update(database.open_sessions())
    mqtt_client = start_mqtt()
    try:
        app.run(host="0.0.0.0", port=config.WEB_PORT)
    finally:
        mqtt_client.loop_stop()
        database.stop()
