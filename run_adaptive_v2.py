#!/usr/bin/env python3
"""Epoch-based adaptive window experiment (SR, errP = 0), version 2.
Usage (from the repository root):  python3 run_adaptive_v2.py
Output: results_wsl/adaptive_v2_epochs.csv and results_wsl/adaptive_v2_summary.csv
"""
import csv
import os
import subprocess

ROOT = os.path.dirname(os.path.abspath(__file__))
SIM_DIR = os.path.join(ROOT, "sim")
RESULTS_DIR = os.path.join(ROOT, "results_wsl")
LOG_PATH = os.path.join(SIM_DIR, "logsr.txt")

RATE, PKTSIZE, NUMPKT = 125000, 125, 5000      # bytes/s, bytes, packets per epoch
PHASES = [10, 30, 100, 30, 60, 10, 100]        # propagation delay (ms) of each phase
EPOCHS_PER_PHASE = 6
DELAYS = [d for d in PHASES for _ in range(EPOCHS_PER_PHASE)]
N_START, N_MIN, N_MAX = 8, 1, 256

SAT = 0.95        # above this throughput/rate ratio, the link is saturated
GAIN = 0.02       # hill: minimum relative gain to accept a larger window
CHANGE = 0.10     # relative throughput change that means "conditions changed"
KEEP = 0.95       # util: a smaller window is accepted if it keeps 95% of the throughput
PROBE_EVERY = 3   # util: in a stable regime, try N/2 every 3 epochs

def run_epoch(delay, n):
    """Run SR once (errP = 0). Return (total time in ms, data packets sent)."""
    cmd = ["java", "-cp", ".", "ARQ", "1", str(delay), str(RATE), str(NUMPKT),
           str(PKTSIZE), "0.00000000", "0.00000000", "SR", str(n)]
    for attempt in range(3):
        if os.path.exists(LOG_PATH):
            os.remove(LOG_PATH)
        try:
            subprocess.run(cmd, cwd=SIM_DIR, check=True, timeout=60, capture_output=True)
            with open(LOG_PATH) as f:
                v = f.read().strip().splitlines()[-1].split()
            return float(v[0]), int(v[5])
        except Exception as e:
            print(f"  retry {attempt + 1} (delay={delay}, N={n}): {e}")
    raise RuntimeError("simulator failed 3 times")


def cycle_estimate(n, tp):
    """Cycle time (ms) estimated from measurements only. None if the link is saturated."""
    if tp >= SAT * RATE:
        return None
    return n * PKTSIZE / tp * 1000


# ---------------------------------------------------------------- hill climbing
def hill_init():
    return {"mode": "SEARCH", "n_ref": None, "tp_ref": None, "key": None, "memory": {}}


def hill_step(n, tp, s):
    cyc = cycle_estimate(n, tp)
    key = None if cyc is None else round(cyc / 5) * 5      # memory key (ms)
    if s["mode"] == "SEARCH":
        if s["tp_ref"] is None:                            # first measurement of a search
            s["key"] = key
        if s["tp_ref"] is None or tp > s["tp_ref"] * (1 + GAIN):
            s["n_ref"], s["tp_ref"] = n, tp                # improvement: accept, go on
            if n < N_MAX:
                return n * 2
            s["mode"] = "HOLD"
            if s["key"] is not None:
                s["memory"][s["key"]] = n
            return n
        s["mode"] = "HOLD"                                 # no improvement: go back
        if s["key"] is not None:
            s["memory"][s["key"]] = s["n_ref"]
        return s["n_ref"]
    # HOLD
    if s["tp_ref"] is None:                                # first epoch after a jump
        s["tp_ref"] = tp
        return n
    if abs(tp - s["tp_ref"]) / s["tp_ref"] <= CHANGE:
        return n                                           # same conditions
    # conditions changed
    if key is not None and key in s["memory"]:             # known regime: jump
        s["n_ref"], s["tp_ref"] = s["memory"][key], None
        return s["n_ref"]
    s["mode"], s["n_ref"], s["tp_ref"], s["key"] = "SEARCH", n, tp, key
    if n < N_MAX:
        return n * 2
    s["mode"] = "HOLD"
    return n


# ------------------------------------------------- smallest sufficient window
def util_init():
    return {"mode": "UP", "n_prev": None, "tp_prev": None, "tp_ref": None, "stable": 0}

def util_step(n, tp, s):
    if s["mode"] == "UP":
        if s["tp_prev"] is None or tp > s["tp_prev"] * (1 + CHANGE):
            s["n_prev"], s["tp_prev"] = n, tp               # still gaining: go on
            if n < N_MAX:
                return n * 2
            s["mode"], s["tp_ref"] = "HOLD", tp
            return n
        s["mode"], s["tp_ref"] = "HOLD", s["tp_prev"]       # plateau: back to previous N
        return s["n_prev"]
    if s["mode"] == "TRIAL":
        from_n, from_tp = s["trial_from"]
        if tp >= KEEP * from_tp:                            # smaller window is enough
            if n > N_MIN:
                s["trial_from"] = (n, tp)
                return n // 2
            s["mode"], s["tp_ref"] = "HOLD", tp
            return n
        s["mode"], s["tp_ref"] = "HOLD", from_tp            # too small: go back
        return from_n
    # HOLD
    s["stable"] += 1
    if tp < s["tp_ref"] * (1 - CHANGE):                     # worse conditions: search again
        s["stable"] = 0
        s["mode"], s["n_prev"], s["tp_prev"] = "UP", n, tp
        if n < N_MAX:
            return n * 2
        s["mode"], s["tp_ref"] = "HOLD", tp
        return n
    if n > N_MIN and (tp > s["tp_ref"] * (1 + CHANGE) or s["stable"] >= PROBE_EVERY):
        s["stable"] = 0                                     # better conditions or periodic probe
        s["mode"], s["trial_from"] = "TRIAL", (n, tp)
        return n // 2
    return n


def run_method(name, fixed_n=None):
    rows, n = [], (fixed_n or N_START)
    state = hill_init() if name == "adaptive_hill" else util_init()
    for epoch, delay in enumerate(DELAYS, start=1):
        time_ms, datasent = run_epoch(delay, n)
        tp = NUMPKT * PKTSIZE / time_ms * 1000
        rows.append({"method": name, "epoch": epoch, "propdelay": delay, "N": n,
                     "time_ms": time_ms, "throughput": round(tp, 1),
                     "throughput_ratio": round(tp / RATE * 100, 2),
                     "retransmissions": datasent - NUMPKT})
        print(f"{name:14s} epoch {epoch:2d} delay={delay:3d} N={n:3d} throughput={tp:9.0f} B/s")
        if name == "adaptive_hill":
            n = hill_step(n, tp, state)
        elif name == "adaptive_util":
            n = util_step(n, tp, state)
    return rows


def convergence(rows, ref_rows):
    """Epochs needed, in each phase, to reach 95% of the throughput of SR_N256."""
    result = []
    for p in range(len(PHASES)):
        sl = slice(p * EPOCHS_PER_PHASE, (p + 1) * EPOCHS_PER_PHASE)
        hit = [i + 1 for i, (r, f) in enumerate(zip(rows[sl], ref_rows[sl]))
               if r["throughput"] >= 0.95 * f["throughput"]]
        result.append(hit[0] if hit else None)
    return result


def overall_tp(rows):
    return len(rows) * NUMPKT * PKTSIZE / sum(r["time_ms"] for r in rows) * 1000


def main():
    os.makedirs(RESULTS_DIR, exist_ok=True)
    methods = [("SR_N8", 8), ("SR_N64", 64), ("SR_N256", 256), ("adaptive_hill", None), ("adaptive_util", None)]
    data = {name: run_method(name, fixed) for name, fixed in methods}

    all_rows = [r for name, _ in methods for r in data[name]]
    with open(os.path.join(RESULTS_DIR, "adaptive_v2_epochs.csv"), "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(all_rows[0].keys()))
        writer.writeheader()
        writer.writerows(all_rows)

    ref = overall_tp(data["SR_N256"])
    summary = []
    for name, _ in methods:
        rows = data[name]
        summary.append({"method": name,
                        "overall_throughput": round(overall_tp(rows), 1),
                        "pct_of_SR_N256": round(overall_tp(rows) / ref * 100, 1),
                        "mean_N": round(sum(r["N"] for r in rows) / len(rows), 1),
                        "convergence_epochs_per_phase": convergence(rows, data["SR_N256"])})
        print(summary[-1])
    with open(os.path.join(RESULTS_DIR, "adaptive_v2_summary.csv"), "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(summary[0].keys()))
        writer.writeheader()
        writer.writerows(summary)


if __name__ == "__main__":
    main()