"""
Parcel-sorter control logic: a scan-cycle state machine with barcode + RFID + weight fusion.
Software simulation written in December 2026; the original Arduino code was not uploaded
(see ../arduino/ for the December 2026 rewrite).
Sensor error rates below are assumed values.

Usage: python sorter_sim.py <results-dir>
"""
import sys, os, json
from dataclasses import dataclass, field
import numpy as np

SCAN_MS = 10                     # PLC-style scan cycle
DEBOUNCE_SCANS = 3               # photo-eye must read the same value 3 scans in a row
N_BINS = 4                       # destination bins 0..3; bin 4 = manual-check bin
MANUAL = 4
WEIGHT_TOL_G = 60                # tolerance when matching measured vs manifest weight

# assumed sensor model
P_BAR_FAIL, P_BAR_WRONG = 0.04, 0.02     # barcode: no read / reads a wrong ID
P_RFID_FAIL, P_RFID_WRONG = 0.05, 0.03   # RFID: no read / cross-reads a neighbouring tag
WEIGHT_SIGMA_G = 15


@dataclass
class Parcel:
    pid: int
    dest: int
    weight_g: float


@dataclass
class Reading:
    barcode: int | None
    rfid: int | None
    weight_g: float


def make_manifest(n, rng):
    return [Parcel(i, int(rng.integers(N_BINS)), float(rng.uniform(200, 5000))) for i in range(n)]


def sense(p, manifest, rng):
    def wrong():
        j = int(rng.integers(len(manifest)))
        return j if j != p.pid else (j + 1) % len(manifest)
    u = rng.random()
    bar = None if u < P_BAR_FAIL else (wrong() if u < P_BAR_FAIL + P_BAR_WRONG else p.pid)
    u = rng.random()
    rf = None if u < P_RFID_FAIL else (wrong() if u < P_RFID_FAIL + P_RFID_WRONG else p.pid)
    return Reading(bar, rf, p.weight_g + rng.normal(0, WEIGHT_SIGMA_G))


# ---------------------------------------------------------------- decision rules
def decide_barcode_only(r, manifest):
    return (manifest[r.barcode].dest, "条码") if r.barcode is not None else (MANUAL, "条码未读到")


def decide_barcode_rfid(r, manifest):
    b, f = r.barcode, r.rfid
    if b is not None and f is not None:
        return (manifest[b].dest, "条码=RFID") if b == f else (MANUAL, "条码与RFID不一致")
    if b is not None:
        return manifest[b].dest, "仅条码"
    if f is not None:
        return manifest[f].dest, "仅RFID"
    return MANUAL, "都未读到"


def decide_fused(r, manifest):
    """Barcode + RFID, with the measured weight used to confirm the ID."""
    ok = lambda i: i is not None and abs(manifest[i].weight_g - r.weight_g) <= WEIGHT_TOL_G
    b, f = r.barcode, r.rfid
    if b is not None and b == f:
        return (manifest[b].dest, "条码=RFID，重量相符") if ok(b) else (MANUAL, "ID一致但重量不符")
    cands = [i for i in {b, f} if ok(i)]
    if len(cands) == 1:
        return manifest[cands[0]].dest, "按重量选定ID"
    return MANUAL, "无法确认ID"


POLICIES = {"仅条码": decide_barcode_only, "条码 + RFID": decide_barcode_rfid, "条码 + RFID + 称重校验": decide_fused}


# ---------------------------------------------------------------- scan-cycle state machine
STATES = ["空闲", "检测到包裹", "识别中", "称重", "决策", "分拣执行", "确认"]


@dataclass
class Controller:
    manifest: list
    policy: callable
    state: str = "空闲"
    stable: int = 0
    last_eye: bool = False
    log: list = field(default_factory=list)

    def debounce(self, eye):
        self.stable = self.stable + 1 if eye == self.last_eye else 1
        self.last_eye = eye
        return eye and self.stable >= DEBOUNCE_SCANS

    def handle(self, t_ms, eye, reading_fn):
        """Called once per scan; returns a (bin, reason) when a parcel has been routed."""
        if self.state == "空闲":
            if self.debounce(eye):
                self.state = "检测到包裹"
        elif self.state == "检测到包裹":
            self.state = "识别中"
        elif self.state == "识别中":
            self.reading = reading_fn()
            self.state = "称重"
        elif self.state == "称重":
            self.state = "决策"
        elif self.state == "决策":
            self.out = self.policy(self.reading, self.manifest)
            self.state = "分拣执行"
        elif self.state == "分拣执行":
            self.state = "确认"
        elif self.state == "确认":
            self.state = "空闲"
            self.stable = 0
            self.log.append((t_ms, *self.out))
            return self.out
        return None


def run_policy_comparison(n, seed):
    rng = np.random.default_rng(seed)
    manifest = make_manifest(n, rng)
    readings = [sense(p, manifest, rng) for p in manifest]   # same readings for every policy
    out = {}
    for name, fn in POLICIES.items():
        wrong = manual = 0
        for p, r in zip(manifest, readings):
            b, _ = fn(r, manifest)
            if b == MANUAL:
                manual += 1
            elif b != p.dest:
                wrong += 1
        out[name] = {"wrong_bin_pct": round(100 * wrong / n, 2), "manual_pct": round(100 * manual / n, 2),
                     "auto_correct_pct": round(100 * (n - wrong - manual) / n, 2)}
    return out


def run_state_machine_demo(n_parcels, seed):
    """Drive the controller scan by scan with a noisy photo-eye signal."""
    rng = np.random.default_rng(seed)
    manifest = make_manifest(n_parcels, rng)
    ctl = Controller(manifest, decide_fused)
    trace, k, t = [], 0, 0
    gap = 0
    while k < n_parcels:
        # photo-eye: parcel present for 12 scans after a gap; 5% chance of a 1-scan glitch
        present = gap >= 20 and ctl.state == "空闲"
        eye = present if rng.random() > 0.05 else not present
        res = ctl.handle(t, eye, lambda: sense(manifest[k], manifest, rng))
        trace.append({"t_ms": t, "eye": bool(eye), "state": ctl.state})
        if res is not None:
            trace[-1].update({"parcel": k, "bin": res[0], "dest": manifest[k].dest, "reason": res[1]})
            k += 1
            gap = 0
        else:
            gap += 1
        t += SCAN_MS
    return trace, manifest


if __name__ == "__main__":
    d = sys.argv[1]
    os.makedirs(d, exist_ok=True)
    cmp = {f"seed{s}": run_policy_comparison(10000, s) for s in range(5)}
    mean = {}
    for name in POLICIES:
        mean[name] = {m: round(float(np.mean([cmp[s][name][m] for s in cmp])), 2)
                      for m in ["wrong_bin_pct", "manual_pct", "auto_correct_pct"]}
    trace, manifest = run_state_machine_demo(12, 1)
    routed = [x for x in trace if "bin" in x]
    json.dump({"assumed_sensor_model": {"barcode_fail": P_BAR_FAIL, "barcode_wrong": P_BAR_WRONG,
                                        "rfid_fail": P_RFID_FAIL, "rfid_wrong": P_RFID_WRONG,
                                        "weight_sigma_g": WEIGHT_SIGMA_G, "weight_tol_g": WEIGHT_TOL_G},
               "parcels_per_run": 10000, "runs": 5, "mean": mean, "per_run": cmp,
               "demo_routed": routed, "scan_ms": SCAN_MS, "debounce_scans": DEBOUNCE_SCANS},
              open(os.path.join(d, "results.json"), "w"), indent=1, ensure_ascii=False)
    json.dump(trace, open(os.path.join(d, "demo_trace.json"), "w"), ensure_ascii=False)
    print(json.dumps(mean, indent=1, ensure_ascii=False))
    for x in routed:
        print(x)
