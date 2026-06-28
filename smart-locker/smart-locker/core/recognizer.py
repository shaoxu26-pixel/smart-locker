import random
from core.models import Parcel, ParcelSize, ParcelStatus


class RecognitionError(Exception):
    pass


class Recognizer:
    """
    包裹识别模块。
    真实场景中对接条码扫描仪/摄像头，这里用模拟数据替代。
    """

    def __init__(self, failure_rate: float = 0.05):
        # 模拟识别失败率，默认 5%
        self.failure_rate = failure_rate
        self.retry_limit = 3

    def recognize(self, parcel: Parcel) -> Parcel:
        """
        识别包裹信息，最多重试 retry_limit 次。
        成功返回更新后的 Parcel，失败抛出 RecognitionError。
        """
        for attempt in range(1, self.retry_limit + 1):
            result = self._scan(parcel)
            if result:
                print(f"  [识别] {parcel.parcel_id} 识别成功（第 {attempt} 次）")
                return parcel
            print(f"  [识别] {parcel.parcel_id} 第 {attempt} 次识别失败，重试...")

        parcel.status = ParcelStatus.EXCEPTION
        raise RecognitionError(f"包裹 {parcel.parcel_id} 识别失败，已超过重试上限")

    def _scan(self, parcel: Parcel) -> bool:
        """模拟扫描，按 failure_rate 随机返回失败"""
        return random.random() > self.failure_rate

    def estimate_size(self, weight_kg: float) -> ParcelSize:
        """根据重量估算尺寸（模拟视觉识别结果）"""
        if weight_kg <= 1.0:
            return ParcelSize.SMALL
        elif weight_kg <= 5.0:
            return ParcelSize.MEDIUM
        else:
            return ParcelSize.LARGE