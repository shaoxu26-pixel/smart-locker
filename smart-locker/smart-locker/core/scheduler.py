from datetime import datetime, timedelta
from core.models import Parcel, Locker, LockerBank, ParcelSize, ParcelStatus, LockerStatus


class SchedulerError(Exception):
    pass


class Scheduler:

    def __init__(self, bank: LockerBank, w1=0.5, w2=0.3, w3=0.2):
        self.bank = bank
        self.w1 = w1
        self.w2 = w2
        self.w3 = w3

    def assign(self, parcel: Parcel) -> Locker:
        available = [l for l in self.bank.available_lockers() if self._fits(parcel, l)]
        if not available:
            available = [l for l in self._rebalance() if self._fits(parcel, l)]
            if not available:
                raise SchedulerError(f"没有能放下包裹 {parcel.parcel_id} 的空格口")

        scored = []
        for locker in available:
            score = self._score(parcel, locker)
            scored.append((score, locker))

        scored.sort(key=lambda x: x[0], reverse=True)
        best_locker = scored[0][1]
        self._lock(parcel, best_locker)
        print(f"  [调度] {parcel.parcel_id} → 格口 {best_locker.locker_id} (得分 {scored[0][0]:.2f})")
        return best_locker

    def _score(self, parcel: Parcel, locker: Locker) -> float:
        return (
            self.w1 * self._size_score(parcel, locker) +
            self.w2 * self._user_concentration_score(parcel, locker) +
            self.w3 * self._zone_balance_score(locker)
        )

    SIZE_ORDER = {ParcelSize.SMALL: 0, ParcelSize.MEDIUM: 1, ParcelSize.LARGE: 2}

    def _fits(self, parcel: Parcel, locker: Locker) -> bool:
        return self.SIZE_ORDER[locker.size] >= self.SIZE_ORDER[parcel.size]

    def _size_score(self, parcel: Parcel, locker: Locker) -> float:
        size_order = self.SIZE_ORDER
        diff = size_order[locker.size] - size_order[parcel.size]
        if diff < 0:
            return 0.0
        elif diff == 0:
            return 1.0
        elif diff == 1:
            return 0.5
        else:
            return 0.1

    def _user_concentration_score(self, parcel: Parcel, locker: Locker) -> float:
        """同一收件人的包裹尽量放在同一区域，方便一次取完"""
        same_user = sum(
            1 for l in self.bank.lockers.values()
            if l.zone == locker.zone and l.status == LockerStatus.OCCUPIED
            and l.current_recipient_id == parcel.recipient_id
        )
        return min(same_user / 3.0, 1.0)

    def _zone_balance_score(self, locker: Locker) -> float:
        zone_lockers = [l for l in self.bank.lockers.values() if l.zone == locker.zone]
        occupied = sum(1 for l in zone_lockers if l.status == LockerStatus.OCCUPIED)
        usage_rate = occupied / len(zone_lockers) if zone_lockers else 1.0
        return 1.0 - usage_rate

    def _lock(self, parcel: Parcel, locker: Locker):
        locker.status = LockerStatus.OCCUPIED
        locker.current_parcel_id = parcel.parcel_id
        locker.current_recipient_id = parcel.recipient_id
        locker.stored_at = datetime.now()
        parcel.status = ParcelStatus.STORED
        parcel.assigned_locker = locker.locker_id

    def _rebalance(self) -> list:
        now = datetime.now()
        released = []
        for locker in self.bank.lockers.values():
            if locker.status == LockerStatus.OCCUPIED and locker.stored_at:
                if now - locker.stored_at > timedelta(hours=48):
                    print(f"  [再平衡] 格口 {locker.locker_id} 超期，标记释放")
                    locker.status = LockerStatus.AVAILABLE
                    locker.current_parcel_id = ""
                    locker.current_recipient_id = ""
                    released.append(locker)
        return released