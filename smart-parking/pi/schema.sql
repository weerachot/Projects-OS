-- ฐานข้อมูล SQLite ของ Smart Parking (app.py รันไฟล์นี้ให้เองตอนเริ่ม)
-- เวลาทุกช่องเก็บเป็น UTC รูปแบบ 2026-12-23T08:00:00+00:00

-- ประวัติสถานะช่องจอด ใช้ทำกราฟหน้า /analysis
CREATE TABLE IF NOT EXISTS parking_history (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    slot_name   TEXT    NOT NULL,
    occupied    INTEGER NOT NULL CHECK (occupied IN (0, 1)),
    distance    REAL,
    rssi        INTEGER,
    recorded_at TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS parking_history_time_idx ON parking_history (recorded_at);

-- เวลาเข้า-ออก: 1 แถว = รถ 1 คันจอด 1 รอบ (exited_at เป็น NULL = ยังจอดอยู่)
CREATE TABLE IF NOT EXISTS parking_sessions (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    slot_name  TEXT NOT NULL,
    entered_at TEXT NOT NULL,
    exited_at  TEXT
);
-- แต่ละช่องมีรถจอดค้างอยู่ได้แค่ 1 รอบ
CREATE UNIQUE INDEX IF NOT EXISTS parking_sessions_open_idx
    ON parking_sessions (slot_name) WHERE exited_at IS NULL;

-- เหตุการณ์ที่ไม้กั้น: opened = เปิด, closed = ปิด, denied = รถมาแต่ไม่มีช่องว่าง
CREATE TABLE IF NOT EXISTS gate_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    event       TEXT NOT NULL CHECK (event IN ('opened', 'closed', 'denied')),
    free_slots  INTEGER NOT NULL,
    recorded_at TEXT NOT NULL
);
