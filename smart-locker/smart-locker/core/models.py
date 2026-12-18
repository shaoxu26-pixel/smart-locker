from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum


class ParcelSize(Enum):
    SMALL = "small"      # 小件：鞋盒以下
    MEDIUM = "medium"    # 中件：鞋盒到行李箱
    LARGE = "large"      # 大件：行李箱以上


class ParcelStatus(Enum):
    PENDING = "pending"          # 待分配
    ASSIGNED = "assigned"        # 已分配格口
    STORED = "stored"            # 已入柜
    PICKED_UP = "picked_up"      # 已取走
    EXCEPTION = "exception"      # 异常


class LockerStatus(Enum):
    AVAILABLE = "available"      # 空闲可用
    OCCUPIED = "occupied"        # 已占用
    RESERVED = "reserved"        # 已锁定（分配中）
    MAINTENANCE = "maintenance"  # 维护中


@dataclass
class Parcel:
    parcel_id: str
    tracking_number: str
    recipient_id: str
    size: ParcelSize
    weight_kg: float
    status: ParcelStatus = ParcelStatus.PENDING
    assigned_locker: str = ""
    arrived_at: datetime = field(default_factory=datetime.now)
    picked_up_at: datetime = ""

    def __str__(self):
        return f"Parcel({self.parcel_id}, {self.recipient_id}, {self.size.value})"


@dataclass
class Locker:
    locker_id: str
    size: ParcelSize          # 格口能容纳的最大尺寸
    zone: str                 # 区域，如 "A", "B", "C"
    status: LockerStatus = LockerStatus.AVAILABLE
    current_parcel_id: str = ""
    current_recipient_id: str = ""
    stored_at: datetime = ""

    @property
    def is_available(self):
        return self.status == LockerStatus.AVAILABLE

    def __str__(self):
        return f"Locker({self.locker_id}, zone={self.zone}, {self.status.value})"


@dataclass
class LockerBank:
    """整个快递柜组，包含若干格口"""
    bank_id: str
    lockers: dict = field(default_factory=dict)  # locker_id -> Locker

    def add_locker(self, locker: Locker):
        self.lockers[locker.locker_id] = locker

    def available_lockers(self):
        return [l for l in self.lockers.values() if l.is_available]

    def get_locker(self, locker_id: str) -> Locker:
        return self.lockers.get(locker_id)

    def summary(self):
        total = len(self.lockers)
        available = len(self.available_lockers())
        return f"LockerBank({self.bank_id}): {available}/{total} 可用"