import json
import os
import random
from datetime import datetime
from core.models import Parcel, Locker, LockerBank, ParcelSize, ParcelStatus, LockerStatus
from core.recognizer import Recognizer, RecognitionError
from core.scheduler import Scheduler, SchedulerError


CONFIG_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "config.json")


def build_locker_bank() -> LockerBank:
    with open(CONFIG_PATH, encoding="utf-8") as f:
        config = json.load(f)

    bank = LockerBank(bank_id=config["bank_id"])
    size_map = {"small": ParcelSize.SMALL, "medium": ParcelSize.MEDIUM, "large": ParcelSize.LARGE}

    for zone_config in config["zones"]:
        for l in zone_config["lockers"]:
            bank.add_locker(Locker(
                locker_id=l["id"],
                size=size_map[l["size"]],
                zone=zone_config["zone"]
            ))
    return bank


def generate_parcels(n: int = 8) -> list:
    """生成模拟包裹批次"""
    parcels = []
    users = ["U001", "U002", "U003", "U004"]
    for i in range(n):
        weight = round(random.uniform(0.2, 8.0), 1)
        parcels.append(Parcel(
            parcel_id=f"P{i+1:03d}",
            tracking_number=f"SF{random.randint(100000, 999999)}",
            recipient_id=random.choice(users),
            size=ParcelSize.SMALL if weight <= 1 else (
                 ParcelSize.MEDIUM if weight <= 5 else ParcelSize.LARGE),
            weight_kg=weight,
        ))
    return parcels


def run():
    print("=" * 50)
    print("  智能快递柜自动分拣系统 v0.1")
    print("=" * 50)

    # 初始化
    bank = build_locker_bank()
    recognizer = Recognizer(failure_rate=0.05)
    scheduler = Scheduler(bank, w1=0.5, w2=0.3, w3=0.2)

    print(f"\n{bank.summary()}\n")

    # 模拟一批包裹到达
    parcels = generate_parcels(n=8)
    print(f"无人车到达，卸载 {len(parcels)} 个包裹\n")

    success, failed = [], []

    for parcel in parcels:
        print(f"处理: {parcel}")
        try:
            recognizer.recognize(parcel)
            scheduler.assign(parcel)
            success.append(parcel)
        except RecognitionError as e:
            print(f"  [异常] 识别失败: {e}")
            failed.append(parcel)
        except SchedulerError as e:
            print(f"  [异常] 分配失败: {e}")
            failed.append(parcel)
        print()

    # 汇总
    print("=" * 50)
    print(f"分拣完成：成功 {len(success)} 件，异常 {len(failed)} 件")
    print(f"\n{bank.summary()}")
    print("\n格口状态：")
    for locker in bank.lockers.values():
        status_str = f"[{locker.status.value}]"
        parcel_str = f"← {locker.current_parcel_id}" if locker.current_parcel_id else ""
        print(f"  {locker.locker_id} ({locker.size.value:6}) {status_str} {parcel_str}")



if __name__ == "__main__":
    import sys
    if "--web" in sys.argv:
        import os
        sys.path.insert(0, os.path.dirname(__file__))
        from simulation.visualizer import app
        print("启动监控面板：http://127.0.0.1:5000")
        app.run(debug=True)
    else:
        run()