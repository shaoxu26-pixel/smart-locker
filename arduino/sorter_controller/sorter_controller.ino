/*
 * 快递分拣机控制器（Arduino Mega 2560）
 *
 * 2026 年 12 月按原设计重写，原始 Arduino 代码未上传、已遗失。
 * 引脚分配、行程延时、重量容差等数值为重写时设定，需按实物标定。
 *
 * 硬件：
 *   光电开关  D2   入口检测（低电平 = 有包裹）
 *   扫码模块  Serial1 (RX1=19, TX1=18)，9600 波特率，一次读码以 '\r' 或 '\n' 结尾
 *   RFID     MFRC522，SPI（SS=53, RST=49）
 *   称重     HX711（DOUT=A0, SCK=A1）
 *   传送带    继电器 D7（高电平 = 运行）
 *   推杆舵机  D8..D11，对应 1..4 号分拣口；传送带末端为人工复核区
 *
 * 结构：10 ms 扫描周期的状态机（类 PLC 写法）
 *   空闲 → 检测到包裹 → 识别 → 称重 → 决策 → 分拣执行 → 确认 → 空闲
 * 识别规则：条码 + RFID + 称重融合，与 sorter-sim/sorter_sim.py 中的规则 3 相同。
 */

#include <SPI.h>
#include <MFRC522.h>
#include <HX711.h>
#include <Servo.h>

// ---------- 引脚 ----------
const uint8_t PIN_PHOTO   = 2;
const uint8_t PIN_BELT    = 7;
const uint8_t PIN_PUSH[4] = {8, 9, 10, 11};
const uint8_t PIN_RFID_SS = 53;
const uint8_t PIN_RFID_RST = 49;
const uint8_t PIN_HX_DOUT = A0;
const uint8_t PIN_HX_SCK  = A1;

// ---------- 参数 ----------
const unsigned long SCAN_MS        = 10;     // 扫描周期
const uint8_t       DEBOUNCE_SCANS = 3;      // 连续 3 个周期一致才算有效
const unsigned long ID_WINDOW_MS   = 800;    // 识别窗口
const uint8_t       WEIGH_SAMPLES  = 10;     // 称重取平均
const float         WEIGHT_TOL_G   = 60.0;   // 重量容差
const float         HX_SCALE       = 420.0;  // 标定系数，需实测
const unsigned long TRAVEL_MS[4]   = {600, 1100, 1600, 2100};  // 称重位到各分拣口的传送时间
const unsigned long END_MS         = 2800;   // 到末端人工复核区
const unsigned long PUSH_HOLD_MS   = 350;    // 推杆伸出保持时间
const uint8_t       SERVO_REST = 0, SERVO_PUSH = 80;
const int8_t        MANUAL = -1;

// ---------- 运单表（示例数据） ----------
struct Manifest {
  const char* barcode;
  uint8_t     uid[4];
  int8_t      bin;        // 0..3
  float       weightG;
};
const Manifest MANIFEST[] = {
  {"SF0001", {0xA1, 0x10, 0x22, 0x01}, 0,  450.0},
  {"SF0002", {0xA1, 0x10, 0x22, 0x02}, 1, 1200.0},
  {"SF0003", {0xA1, 0x10, 0x22, 0x03}, 2,  300.0},
  {"SF0004", {0xA1, 0x10, 0x22, 0x04}, 3, 2650.0},
  {"SF0005", {0xA1, 0x10, 0x22, 0x05}, 0,  820.0},
};
const uint8_t MANIFEST_N = sizeof(MANIFEST) / sizeof(MANIFEST[0]);

// ---------- 状态 ----------
enum State { IDLE, DETECTED, IDENTIFY, WEIGH, DECIDE, ACTUATE, CONFIRM };
State state = IDLE;
unsigned long stateSince = 0;

MFRC522 rfid(PIN_RFID_SS, PIN_RFID_RST);
HX711   scale;
Servo   pusher[4];

bool photoStable = false;      // 去抖后的光电信号
uint8_t photoCount = 0;
bool photoPrev = false;

char    barcodeBuf[24];
uint8_t barcodeLen = 0;
int8_t  idxBarcode = -1;       // 条码对应的运单行，-1 = 未读到或不在表中
int8_t  idxRfid    = -1;
float   weightG    = 0;
float   weightSum  = 0;
uint8_t weightN    = 0;
int8_t  targetBin  = MANUAL;

unsigned long tLastScan = 0;
unsigned long nTotal = 0, nSorted = 0, nManual = 0;

// ---------- 工具函数 ----------
void setState(State s) { state = s; stateSince = millis(); }
unsigned long inState() { return millis() - stateSince; }

int8_t findByBarcode(const char* code) {
  for (uint8_t i = 0; i < MANIFEST_N; i++)
    if (strcmp(code, MANIFEST[i].barcode) == 0) return i;
  return -1;
}

int8_t findByUid(const byte* uid, byte len) {
  if (len != 4) return -1;
  for (uint8_t i = 0; i < MANIFEST_N; i++)
    if (memcmp(uid, MANIFEST[i].uid, 4) == 0) return i;
  return -1;
}

bool weightMatches(int8_t idx) {
  return idx >= 0 && fabs(weightG - MANIFEST[idx].weightG) <= WEIGHT_TOL_G;
}

// 条码 + RFID + 称重融合：返回分拣口 0..3，或 MANUAL
int8_t decide() {
  if (idxBarcode >= 0 && idxBarcode == idxRfid)
    return weightMatches(idxBarcode) ? MANIFEST[idxBarcode].bin : MANUAL;
  // 两者不一致或只读到一个：在读到的 ID 里找重量相符的，唯一才分拣
  bool okB = weightMatches(idxBarcode);
  bool okR = weightMatches(idxRfid);
  if (okB && !okR) return MANIFEST[idxBarcode].bin;
  if (okR && !okB) return MANIFEST[idxRfid].bin;
  return MANUAL;
}

// 输入采样 + 去抖（每个扫描周期调用一次）
void scanInputs() {
  bool raw = (digitalRead(PIN_PHOTO) == LOW);
  if (raw == photoPrev) {
    if (photoCount < DEBOUNCE_SCANS) photoCount++;
  } else {
    photoCount = 1;
    photoPrev = raw;
  }
  if (photoCount >= DEBOUNCE_SCANS) photoStable = raw;

  // 扫码模块：非阻塞读取
  while (Serial1.available()) {
    char c = Serial1.read();
    if (c == '\r' || c == '\n') {
      if (barcodeLen > 0) {
        barcodeBuf[barcodeLen] = '\0';
        if (state == IDENTIFY && idxBarcode < 0) idxBarcode = findByBarcode(barcodeBuf);
        barcodeLen = 0;
      }
    } else if (barcodeLen < sizeof(barcodeBuf) - 1) {
      barcodeBuf[barcodeLen++] = c;
    }
  }
}

void logResult() {
  Serial.print(F("包裹 #")); Serial.print(nTotal);
  Serial.print(F("  条码=")); Serial.print(idxBarcode >= 0 ? MANIFEST[idxBarcode].barcode : "-");
  Serial.print(F("  RFID=")); Serial.print(idxRfid >= 0 ? MANIFEST[idxRfid].barcode : "-");
  Serial.print(F("  重量=")); Serial.print(weightG, 0); Serial.print(F("g  → "));
  if (targetBin == MANUAL) Serial.println(F("人工复核"));
  else { Serial.print(F("分拣口 ")); Serial.println(targetBin + 1); }
}

// ---------- 状态机 ----------
void runStateMachine() {
  switch (state) {
    case IDLE:
      digitalWrite(PIN_BELT, HIGH);
      if (photoStable) setState(DETECTED);
      break;

    case DETECTED:              // 包裹到识别位，停带
      digitalWrite(PIN_BELT, LOW);
      idxBarcode = idxRfid = -1;
      targetBin = MANUAL;
      weightSum = 0;
      weightN = 0;
      nTotal++;
      setState(IDENTIFY);
      break;

    case IDENTIFY:              // 条码由 scanInputs() 填入，这里读 RFID
      if (idxRfid < 0 && rfid.PICC_IsNewCardPresent() && rfid.PICC_ReadCardSerial()) {
        idxRfid = findByUid(rfid.uid.uidByte, rfid.uid.size);
        rfid.PICC_HaltA();
      }
      if ((idxBarcode >= 0 && idxRfid >= 0) || inState() > ID_WINDOW_MS) setState(WEIGH);
      break;

    case WEIGH:                 // 每个周期最多取一个样本，不阻塞扫描
      if (scale.is_ready()) {
        weightSum += scale.get_units(1);
        weightN++;
      }
      if (weightN >= WEIGH_SAMPLES) {
        weightG = weightSum / weightN;
        setState(DECIDE);
      } else if (inState() > 2000) {
        weightG = -1;           // 称重超时，决策时不会匹配
        setState(DECIDE);
      }
      break;

    case DECIDE:
      targetBin = decide();
      logResult();
      digitalWrite(PIN_BELT, HIGH);
      setState(ACTUATE);
      break;

    case ACTUATE: {             // 按传送时间到位后推出
      if (targetBin == MANUAL) {
        if (inState() >= END_MS) { nManual++; setState(CONFIRM); }
        break;
      }
      unsigned long t = TRAVEL_MS[targetBin];
      if (inState() >= t && inState() < t + PUSH_HOLD_MS) {
        pusher[targetBin].write(SERVO_PUSH);
      } else if (inState() >= t + PUSH_HOLD_MS) {
        pusher[targetBin].write(SERVO_REST);
        nSorted++;
        setState(CONFIRM);
      }
      break;
    }

    case CONFIRM:               // 等光电信号恢复，避免同一包裹重复触发
      if (!photoStable) setState(IDLE);
      break;
  }
}

void setup() {
  Serial.begin(115200);
  Serial1.begin(9600);
  pinMode(PIN_PHOTO, INPUT_PULLUP);
  pinMode(PIN_BELT, OUTPUT);
  digitalWrite(PIN_BELT, LOW);
  for (uint8_t i = 0; i < 4; i++) {
    pusher[i].attach(PIN_PUSH[i]);
    pusher[i].write(SERVO_REST);
  }
  SPI.begin();
  rfid.PCD_Init();
  scale.begin(PIN_HX_DOUT, PIN_HX_SCK);
  scale.set_scale(HX_SCALE);
  scale.tare();
  Serial.println(F("分拣控制器启动"));
  setState(IDLE);
}

void loop() {
  unsigned long now = millis();
  if (now - tLastScan < SCAN_MS) return;
  tLastScan = now;
  scanInputs();
  runStateMachine();
}
