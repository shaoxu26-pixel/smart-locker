# 智能快递分拣系统

本科大学生创新项目（南京航空航天大学），我负责控制模块。仓库包含三部分：

| 目录 | 内容 | 说明 |
|---|---|---|
| `smart-locker/smart-locker/` | Python：包裹识别重试、格口分配调度、Flask 网页看板 | 原有代码，2026 年 12 月修了几处 bug |
| `arduino/` | 分拣机控制器（Arduino Mega）：光电检测、扫码、RFID、称重、推杆 | Arduino 部分原始代码未上传，此为 2026 年 12 月按原设计重写 |
| `sorter-sim/` | 分拣控制逻辑的软件仿真和三种识别规则对比 | 2026 年 12 月新增 |

## 整体流程

```
入口光电开关 → 停带 → 扫码 + 读 RFID → 称重 → 融合判定 → 推杆送对应分拣口 / 末端人工复核
```

控制器按 10 ms 扫描周期运行状态机，光电信号连续 3 个周期一致才算有效。识别时条码和 RFID 结果一致且重量与运单相符才自动分拣；两者不一致时用重量确认，仍无法确定的送人工复核。

## 结果（仿真，传感器误读率为设定值）

| 识别规则 | 送错区 | 人工复核 |
|---|---:|---:|
| 仅条码 | 1.53% | 3.91% |
| 条码 + RFID | 0.18% | 5.16% |
| 条码 + RFID + 称重 | 0.01% | 0.64% |

详见 `sorter-sim/README.md`。

## 运行

```bash
# 格口分配调度
cd smart-locker/smart-locker
pip install -r requirements.txt
python main.py            # 命令行演示
python main.py --web      # 网页看板

# 分拣仿真
cd sorter-sim
pip install -r requirements.txt
python sorter_sim.py results
```

Arduino 部分见 `arduino/README.md`。

## 2026 年 12 月的修改

- 调度：不再把包裹分到放不下的小格口（原来大件会被分到小格口）
- 调度：“用户集中度”改为统计同一收件人的包裹，原来统计的是区域内所有已占用格口
- `main.py`：配置文件路径改为相对脚本位置，可在任意目录运行
- 删除误提交的 `__pycache__` 和几个空文件，补 `.gitignore`、`requirements.txt` 和 `docs/design.md`

## English

Undergraduate innovation project at NUAA: an automated parcel sorting system. `smart-locker/` is the original Python code (recognition retries, locker-assignment scheduler, Flask dashboard), with a few bug fixes in December 2026. The original Arduino controller code was not uploaded; `arduino/` is a December 2026 rewrite following the original design (10 ms scan-cycle state machine, debounced photo-eye, barcode + RFID + weight fusion). `sorter-sim/` is a software simulation comparing three ID policies with assumed sensor error rates.
