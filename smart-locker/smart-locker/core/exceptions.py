class SmartLockerError(Exception):
    """系统基础异常"""
    pass

class RecognitionError(SmartLockerError):
    """包裹识别失败"""
    pass

class SchedulerError(SmartLockerError):
    """格口分配失败"""
    pass

class LockerFullError(SchedulerError):
    """格口全满"""
    pass

class ParcelDamagedError(SmartLockerError):
    """包裹破损"""
    def __init__(self, parcel_id: str):
        self.parcel_id = parcel_id
        super().__init__(f"包裹 {parcel_id} 检测到破损，已隔离")