"""จำลอง ESP32 ทุกช่องจอดและไม้กั้น เพื่อทดสอบระบบก่อนมีบอร์ดจริง
ใช้: python3 sim_esp32.py            (Ctrl+C เพื่อหยุด)
     python3 sim_esp32.py A1 A2     เลือกเฉพาะบางช่อง

รถมาถึงไม้กั้น -> Pi สั่งเปิด -> รถผ่าน ไม้กั้นปิด -> รถจอดในช่องว่าง -> จอดสักพักแล้วออก
คำเตือน: ข้อมูลจำลองจะถูกบันทึกลงฐานข้อมูลเหมือนข้อมูลจริง"""
import json
import random
import sys
import threading
import time

import paho.mqtt.client as mqtt

import config

names = sys.argv[1:] or config.EXPECTED_SLOTS
occupied = {n: False for n in names}
leave_at = {}
gate = {"car": False, "gate": "closed"}
opened = threading.Event()


def connect(client_id, base):
    c = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
    c.username_pw_set(config.MQTT_USER, config.MQTT_PASS)
    c.will_set(f"{base}/online", "0", qos=1, retain=True)
    c.connect(config.MQTT_HOST, config.MQTT_PORT, 30)
    c.loop_start()
    c.publish(f"{base}/online", "1", qos=1, retain=True)
    return c


def on_command(client, userdata, msg):
    if msg.payload == b"open" and gate["car"]:
        opened.set()


def send_slot(n):
    dist = round(random.uniform(5, 25) if occupied[n] else random.uniform(80, 200), 1)
    msg = {"slot": n, "occupied": occupied[n], "distance": dist, "rssi": -55}
    clients[n].publish(f"{config.TOPIC_PREFIX}/{n}/state", json.dumps(msg), qos=1, retain=True)


def send_gate(**change):
    gate.update(change)
    msg = {**gate, "distance": 8.0 if gate["car"] else 60.0, "rssi": -55}
    gate_client.publish(f"{config.GATE_TOPIC}/state", json.dumps(msg), qos=1, retain=True)


def wait(seconds):
    """รอโดยให้รถที่ครบเวลาออกจากช่อง และส่ง heartbeat ทุก 5 วินาที"""
    end = time.time() + seconds
    while True:
        for n in [n for n, t in leave_at.items() if time.time() >= t]:
            del leave_at[n]
            occupied[n] = False
            print(f"{n}: รถออก")
            send_slot(n)
        if time.time() - wait.last_beat >= 5:
            wait.last_beat = time.time()
            for n in names:
                send_slot(n)
            send_gate()
        if time.time() >= end or (gate["car"] and opened.is_set()):
            return
        time.sleep(0.2)


wait.last_beat = 0
clients = {n: connect(f"sim-{n}", f"{config.TOPIC_PREFIX}/{n}") for n in names}
gate_client = connect("sim-gate", config.GATE_TOPIC)
gate_client.on_message = on_command
gate_client.subscribe(f"{config.GATE_TOPIC}/cmd", qos=1)
print(f"จำลองช่อง: {', '.join(names)} และไม้กั้น")
try:
    while True:
        wait(random.uniform(3, 6))
        opened.clear()
        print("ไม้กั้น: รถมาถึง")
        send_gate(car=True)
        while not opened.is_set():
            wait(1)
        print("ไม้กั้น: เปิด")
        send_gate(gate="open")
        time.sleep(2)
        send_gate(car=False)
        wait(3)
        print("ไม้กั้น: ปิด")
        send_gate(gate="closed")
        free = [n for n in names if not occupied[n]]
        if free:
            n = random.choice(free)
            occupied[n] = True
            leave_at[n] = time.time() + random.uniform(20, 60)
            print(f"{n}: รถเข้าจอด")
            send_slot(n)
except KeyboardInterrupt:
    for base, c in [(f"{config.TOPIC_PREFIX}/{n}", c) for n, c in clients.items()] + [
            (config.GATE_TOPIC, gate_client)]:
        c.publish(f"{base}/online", "0", qos=1, retain=True).wait_for_publish()
        c.loop_stop()
