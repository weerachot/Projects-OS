"""เก็บและอ่านข้อมูลใน SQLite

การเขียนทั้งหมดทำในเธรดเดียวผ่านคิว เธรดที่รับ MQTT จึงไม่ต้องรอ SD card
ส่วนหน้าเว็บเปิดการเชื่อมต่อของตัวเองเพื่ออ่าน (โหมด WAL อ่านพร้อมเขียนได้)
"""
import logging
import os
import queue
import sqlite3
import threading
from contextlib import closing
from datetime import datetime, timezone

import config

logger = logging.getLogger(__name__)
_queue = queue.Queue(maxsize=10000)
_thread = None
_STOP = object()


def _connect():
    db = sqlite3.connect(config.DB_PATH, timeout=10)
    db.row_factory = sqlite3.Row
    return db


def start():
    """สร้างตาราง (ถ้ายังไม่มี) แล้วเริ่มเธรดเขียนข้อมูล"""
    global _thread
    schema = os.path.join(os.path.dirname(os.path.abspath(__file__)), "schema.sql")
    with closing(_connect()) as db, open(schema, encoding="utf-8") as f:
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript(f.read())
    _thread = threading.Thread(target=_writer, daemon=True, name="sqlite-writer")
    _thread.start()


def stop():
    """เขียนข้อมูลที่ค้างในคิวให้หมดก่อนปิดโปรแกรม"""
    if _thread is not None:
        _queue.put(_STOP)
        _thread.join(timeout=10)


def _put(item):
    try:
        _queue.put_nowait(item)
    except queue.Full:
        logger.error("คิวบันทึกข้อมูลเต็ม ข้อมูลไม่ถูกบันทึก: %s", item[0])


def save_state(record):
    _put(("state", record))


def save_gate_event(event, free_slots, at):
    _put(("gate", (event, free_slots, at)))


def _writer():
    last_saved = {}  # ช่อง -> (occupied, เวลา) ของประวัติแถวล่าสุดที่บันทึก
    with closing(_connect()) as db:
        while True:
            item = _queue.get()
            if item is _STOP:
                return
            kind, data = item
            try:
                with db:  # 1 ข้อความ = 1 transaction
                    if kind == "state":
                        saved = _write_state(db, data, last_saved.get(data["slot_name"]))
                    else:
                        db.execute(
                            "INSERT INTO gate_events (event, free_slots, recorded_at)"
                            " VALUES (?, ?, ?)", data)
                if kind == "state":
                    last_saved[data["slot_name"]] = saved
            except sqlite3.Error as exc:
                logger.error("บันทึก SQLite ไม่สำเร็จ: %s", exc)


def _write_state(db, r, last):
    slot, occupied, at = r["slot_name"], r["occupied"], r["recorded_at"]
    # เทียบกับฐานข้อมูลทุกครั้ง จึงยังถูกต้องแม้โปรแกรมเพิ่งเริ่มใหม่
    if occupied:
        db.execute(
            "INSERT INTO parking_sessions (slot_name, entered_at) SELECT ?, ?"
            " WHERE NOT EXISTS (SELECT 1 FROM parking_sessions"
            " WHERE slot_name = ? AND exited_at IS NULL)", (slot, at, slot))
    else:
        db.execute(
            "UPDATE parking_sessions SET exited_at = ?"
            " WHERE slot_name = ? AND exited_at IS NULL", (at, slot))

    now = datetime.fromisoformat(at)
    if last and last[0] == occupied and (
            (now - last[1]).total_seconds() < config.HISTORY_INTERVAL_S):
        return last
    db.execute(
        "INSERT INTO parking_history (slot_name, occupied, distance, rssi, recorded_at)"
        " VALUES (?, ?, ?, ?, ?)", (slot, occupied, r["distance"], r["rssi"], at))
    return occupied, now


def _rows(sql, params=()):
    with closing(_connect()) as db:
        return [dict(row) for row in db.execute(sql, params)]


def open_sessions():
    """รถที่ยังจอดอยู่ตามฐานข้อมูล: {ช่อง: เวลาเข้า}"""
    return {r["slot_name"]: r["entered_at"] for r in _rows(
        "SELECT slot_name, entered_at FROM parking_sessions WHERE exited_at IS NULL")}


def sessions(limit):
    return _rows(
        "SELECT id, slot_name, entered_at, exited_at FROM parking_sessions"
        " ORDER BY entered_at DESC, id DESC LIMIT ?", (limit,))


def gate_events(limit):
    return _rows(
        "SELECT id, event, free_slots, recorded_at FROM gate_events"
        " ORDER BY id DESC LIMIT ?", (limit,))


# แบ่งเวลาเป็นช่วงละ 15 นาที แล้วใช้สถานะสุดท้ายของแต่ละช่องจอดในช่วงนั้น
_LATEST = """
    WITH latest AS (
        SELECT CAST(strftime('%s', recorded_at) AS INTEGER) / 900 * 900 AS bucket,
               slot_name, occupied, MAX(id)
        FROM parking_history
        WHERE recorded_at >= ? AND recorded_at < ?
        GROUP BY bucket, slot_name
    )
"""


def timeline(start, end):
    rows = _rows(_LATEST + """
        SELECT bucket, SUM(1 - occupied) AS free_slots, SUM(occupied) AS occupied_slots,
               COUNT(*) AS reporting_slots,
               ROUND(100.0 * SUM(occupied) / COUNT(*), 1) AS utilization_pct
        FROM latest GROUP BY bucket ORDER BY bucket""", (start, end))
    for r in rows:
        r["bucket"] = datetime.fromtimestamp(r["bucket"], timezone.utc).isoformat()
    return rows


def by_slot(start, end):
    return _rows(_LATEST + """
        SELECT slot_name, COUNT(*) AS reporting_buckets, SUM(occupied) AS occupied_buckets,
               SUM(1 - occupied) AS free_buckets,
               ROUND(100.0 * SUM(occupied) / COUNT(*), 1) AS utilization_pct
        FROM latest GROUP BY slot_name ORDER BY slot_name""", (start, end))
