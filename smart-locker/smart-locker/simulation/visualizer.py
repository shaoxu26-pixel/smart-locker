from flask import Flask, jsonify, render_template_string, request
import json, os, sys, random, string
from datetime import datetime, timedelta
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from core.models import ParcelSize, ParcelStatus, LockerStatus
from core.recognizer import Recognizer, RecognitionError
from core.scheduler import Scheduler, SchedulerError
from main import build_locker_bank, generate_parcels

app = Flask(__name__)

bank = build_locker_bank()
recognizer = Recognizer(failure_rate=0.05)
scheduler = Scheduler(bank, w1=0.5, w2=0.3, w3=0.2)
logs = []
pickup_codes = {}


def generate_code():
    return ''.join(random.choices(string.digits, k=6))


def bank_to_dict():
    zones = {}
    now = datetime.now()
    for locker in bank.lockers.values():
        z = locker.zone
        if z not in zones:
            zones[z] = []
        hours_stored = None
        overstay = False
        if locker.stored_at and locker.status == LockerStatus.OCCUPIED:
            hours_stored = (now - locker.stored_at).total_seconds() / 3600
            overstay = hours_stored > 48
        code = next((c for c, lid in pickup_codes.items() if lid == locker.locker_id), None)
        zones[z].append({
            "id": locker.locker_id,
            "size": locker.size.value,
            "status": locker.status.value,
            "parcel": locker.current_parcel_id or "",
            "hours_stored": round(hours_stored, 1) if hours_stored else None,
            "overstay": overstay,
            "pickup_code": code or ""
        })
    total = len(bank.lockers)
    available = len(bank.available_lockers())
    occupied = sum(1 for l in bank.lockers.values() if l.status == LockerStatus.OCCUPIED)
    overstay_count = sum(
        1 for l in bank.lockers.values()
        if l.stored_at and l.status == LockerStatus.OCCUPIED
        and (now - l.stored_at).total_seconds() / 3600 > 48
    )
    return {
        "bank_id": bank.bank_id,
        "stats": {"total": total, "available": available,
                  "occupied": occupied, "overstay": overstay_count},
        "zones": zones
    }


@app.route("/")
def index():
    return render_template_string(open(
        os.path.join(os.path.dirname(__file__), "template.html"),
        encoding="utf-8").read())


@app.route("/api/status")
def status():
    return jsonify(bank_to_dict())


@app.route("/api/run", methods=["POST"])
def run_batch():
    parcels = generate_parcels(n=8)
    batch_logs = []
    for parcel in parcels:
        try:
            recognizer.recognize(parcel)
            locker = scheduler.assign(parcel)
            code = generate_code()
            pickup_codes[code] = locker.locker_id
            batch_logs.append({
                "type": "success",
                "msg": f"{parcel.parcel_id} → {locker.locker_id} ({locker.size.value}) · 取件码 {code}"
            })
        except RecognitionError:
            batch_logs.append({
                "type": "error",
                "msg": f"{parcel.parcel_id} 识别失败，已标记待人工处理"
            })
        except SchedulerError:
            oldest = min(
                (l for l in bank.lockers.values()
                 if l.status == LockerStatus.OCCUPIED and l.stored_at),
                key=lambda l: l.stored_at,
                default=None
            )
            if oldest:
                freed_parcel = oldest.current_parcel_id
                old_code = next((c for c, lid in pickup_codes.items()
                                 if lid == oldest.locker_id), None)
                if old_code:
                    del pickup_codes[old_code]
                oldest.status = LockerStatus.AVAILABLE
                oldest.current_parcel_id = None
                oldest.stored_at = None
                locker = scheduler.assign(parcel)
                code = generate_code()
                pickup_codes[code] = locker.locker_id
                batch_logs.append({
                    "type": "warning",
                    "msg": f"格口满，{freed_parcel} 被再平衡释放 → {parcel.parcel_id} 入 {locker.locker_id}，取件码 {code}"
                })
            else:
                batch_logs.append({
                    "type": "error",
                    "msg": f"{parcel.parcel_id} 格口已满，无法分配"
                })
    logs.extend(batch_logs)
    return jsonify({"logs": batch_logs, "bank": bank_to_dict()})


@app.route("/api/pickup", methods=["POST"])
def pickup():
    code = request.json.get("code", "").strip()
    if not code:
        return jsonify({"ok": False, "msg": "请输入取件码"})
    locker_id = pickup_codes.get(code)
    if not locker_id:
        return jsonify({"ok": False, "msg": "取件码无效或已使用"})
    locker = bank.get_locker(locker_id)
    if not locker or locker.status != LockerStatus.OCCUPIED:
        return jsonify({"ok": False, "msg": "格口异常，请联系管理员"})
    parcel_id = locker.current_parcel_id
    locker.status = LockerStatus.AVAILABLE
    locker.current_parcel_id = ""
    locker.stored_at = ""
    del pickup_codes[code]
    log = {"type": "pickup", "msg": f"{parcel_id} 已取出，格口 {locker_id} 释放"}
    logs.append(log)
    return jsonify({"ok": True, "msg": f"取件成功！请取走 {locker_id} 格口的包裹",
                    "bank": bank_to_dict(), "log": log})


@app.route("/api/reset", methods=["POST"])
def reset():
    global bank, scheduler
    bank = build_locker_bank()
    scheduler = Scheduler(bank, w1=0.5, w2=0.3, w3=0.2)
    logs.clear()
    pickup_codes.clear()
    return jsonify({"ok": True, "bank": bank_to_dict()})


@app.route("/api/logs")
def get_logs():
    return jsonify(logs)