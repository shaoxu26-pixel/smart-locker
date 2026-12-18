# 分拣控制逻辑仿真

2026 年 12 月新增的软件仿真，传感器误读率为设定值。控制器的 Arduino 代码见 `../arduino/`。

## 实现方法

控制器按 10 ms 扫描周期运行的状态机：

```
空闲 → 检测到包裹 → 识别中 → 称重 → 决策 → 分拣执行 → 确认 → 空闲
```

光电开关信号连续 3 个周期一致才算有效（去抖）。

三种识别规则：

1. 仅条码
2. 条码 + RFID：两者一致才分拣，不一致送人工复核
3. 条码 + RFID + 称重：用实测重量和运单重量比对来确认 ID

| 读取情况 | 处理（规则 3） |
|---|---|
| 条码 = RFID，重量相符 | 送目标区 |
| 条码 = RFID，重量不符 | 人工复核 |
| 两者不一致或只读到一个 | 在读到的 ID 中找重量相符的，唯一则按其分拣，否则人工复核 |
| 都未读到 | 人工复核 |

传感器模型（设定值）：条码 4% 读不到、2% 读错；RFID 5% 读不到、3% 串读相邻标签；称重误差 σ = 15 g，比对容差 60 g。包裹重量 0.2–5 kg 均匀分布。

## 结果

5 轮 × 10,000 个包裹，三种规则使用相同的传感器读数：

| 规则 | 送错区 | 人工复核 | 自动送对 |
|---|---:|---:|---:|
| 仅条码 | 1.53% | 3.91% | 94.56% |
| 条码 + RFID | 0.18% | 5.16% | 94.66% |
| 条码 + RFID + 称重 | 0.01% | 0.64% | 99.36% |

![规则对比](results/policy_compare.png)

只加 RFID 时送错减少，但两者不一致的包裹都进了人工复核；加入重量后，多数不一致的情况可以自动判定。

`web/index.html` 是同一套规则的浏览器动画，下载后直接用浏览器打开即可。

## 运行

```bash
pip install -r requirements.txt
python sorter_sim.py results        # 规则对比 + 状态机逐周期运行记录
python plot_results.py results      # 生成 results/policy_compare.png
```

## 文件

- `sorter_sim.py`：传感器模型、识别规则、扫描周期状态机
- `plot_results.py`：画图
- `web/index.html`：浏览器动画演示
- `results/`：仿真结果

## English

A software simulation, written in December 2026, of the control logic from an undergraduate parcel-sorting machine project (see ../arduino/ for the controller code). The controller is a 10 ms scan-cycle state machine with a debounced photo-eye input. Three ID policies are compared on 5 × 10,000 parcels with assumed sensor error rates: adding a weight check to barcode + RFID cuts the wrong-bin rate from 1.53% (barcode only) to 0.01% and manual checks from 3.91% to 0.64%.
