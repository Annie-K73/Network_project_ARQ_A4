#!/usr/bin/env python3
"""Epoch-based adaptive window experiment (SR, errP = 0).
Usage (from the repository root):  python3 run_adaptive.py
Output: results_wsl/adaptive_epochs.csv and results_wsl/adaptive_summary.csv
"""
import csv
import os
import subprocess

ROOT = os.path.dirname(os.path.abspath(__file__))
SIM_DIR = os.path.join(ROOT, "sim")
RESULTS_DIR = os.path.join(ROOT, "results_wsl")
LOG_PATH = os.path.join(SIM_DIR, "logsr.txt")

RATE = 125000 # bytes/s
PKTSIZE = 125 # bytes
NUMPKT = 10000 # packets per epoch
DELAYS = [10, 10, 30, 30, 60, 60, 100, 100, 30, 10]   # propdelay (ms) per epoch
N_START, N_MIN, N_MAX = 8, 1, 256
FIXED_N = [8, 64, 256]
UTIL_TARGET = 95.0  # % (adaptive_util)
TOLERANCE = 1.01 # a throughput gain below 1% is not an improvement


def run_epoch(delay, n):
    """Run SR once (errP = 0) and return the total time in ms."""
    cmd = ["java", "-cp", ".", "ARQ", "1", str(delay), str(RATE), str(NUMPKT),
           str(PKTSIZE), "0.00000000", "0.00000000", "SR", str(n)]
    for attempt in range(3):
        if os.path.exists(LOG_PATH):
            os.remove(LOG_PATH)
        try:
            subprocess.run(cmd, cwd=SIM_DIR, check=True, timeout=60, capture_output=True)
            with open(LOG_PATH) as f:
                return float(f.read().strip().splitlines()[-1].split()[0])
        except Exception as e:
            print(f"  retry {attempt + 1} (delay={delay}, N={n}): {e}")
    raise RuntimeError("simulator failed 3 times")


def throughput(time_ms):
    return NUMPKT * PKTSIZE / time_ms * 1000 # bytes/s


def next_n_hill(n, tp, state):
    """Hill climbing: keep the direction if throughput improved, else reverse it."""
    if state["prev_tp"] is not None and tp <= state["prev_tp"] * TOLERANCE:
        state["direction"] *= -1
    state["prev_tp"] = tp
    new_n = n * 2 if state["direction"] > 0 else n // 2
    return max(N_MIN, min(N_MAX, new_n))


def next_n_util(n, tp, state):
    """Double N while the link is not saturated, otherwise keep N."""
    if tp / RATE * 100 < UTIL_TARGET:
        return min(N_MAX, n * 2)
    return n


def run_method(name, fixed_n=None):
    rows, n = [], (fixed_n if fixed_n else N_START)
    state = {"direction": +1, "prev_tp": None}
    for epoch, delay in enumerate(DELAYS, start=1):
        time_ms = run_epoch(delay, n)
        tp = throughput(time_ms)
        rows.append({"method": name, "epoch": epoch, "propdelay": delay, "N": n,
                     "time_ms": time_ms, "throughput": round(tp, 1),
                     "utilization": round(tp / RATE * 100, 2)})
        print(f"{name:14s} epoch {epoch:2d} delay={delay:3d} N={n:3d} throughput={tp:9.0f} B/s")
        if name == "adaptive_hill":
            n = next_n_hill(n, tp, state)
        elif name == "adaptive_util":
            n = next_n_util(n, tp, state)
    return rows


def main():
    os.makedirs(RESULTS_DIR, exist_ok=True)
    methods = [(f"SR_N{n}", n) for n in FIXED_N] + \
              [("adaptive_hill", None), ("adaptive_util", None)]
    all_rows = []
    for name, fixed in methods:
        all_rows += run_method(name, fixed)

    with open(os.path.join(RESULTS_DIR, "adaptive_epochs.csv"), "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(all_rows[0].keys()))
        writer.writeheader()
        writer.writerows(all_rows)

    # Overall throughput = total bytes / total time over the 10 epochs
    summary = []
    for name, _ in methods:
        rows = [r for r in all_rows if r["method"] == name]
        total_time = sum(r["time_ms"] for r in rows)
        overall = len(rows) * NUMPKT * PKTSIZE / total_time * 1000
        summary.append({"method": name, "overall_throughput": round(overall, 1),
                        "overall_utilization": round(overall / RATE * 100, 2)})
        print(f"{name:14s} overall throughput = {overall:9.0f} B/s")
    with open(os.path.join(RESULTS_DIR, "adaptive_summary.csv"), "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(summary[0].keys()))
        writer.writeheader()
        writer.writerows(summary)


if __name__ == "__main__":
    main()