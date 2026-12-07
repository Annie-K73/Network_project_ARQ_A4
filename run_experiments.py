#!/usr/bin/env python3
"""Run the Java ARQ simulator for several experiments and average the results.

Usage (from the repository root):
    python run_experiments.py exp1 exp2 exp3     # or: all
    python run_experiments.py exp1 --runs 2      # quick test
"""
import argparse
import sys
sys.argv[1:]
import csv
import os
import statistics
import subprocess
from datetime import datetime

ROOT = os.path.dirname(os.path.abspath(__file__))
SIM_DIR = os.path.join(ROOT, "sim")
RESULTS_DIR = os.path.join(ROOT, "results")
RAW_FILE = os.path.join(RESULTS_DIR, "raw_runs.csv")

# Default values. trace is always 1 (write to log only).
DEFAULTS = {"propdelay": 30, "rate": 125000, "numpkt": 10000,
            "pktsize": 125, "errP": 0.0001, "dropP": 0, "N": 8}

# One parameter varies per experiment, all the others keep their default value.
EXPERIMENTS = {
    "exp1": {"param": "N",
             "values": [1, 2, 4, 8, 16, 32, 64],
             "protocols": ["GBN", "SR"]},
    "exp2": {"param": "errP",
             "values": [0, 0.00002, 0.00004, 0.00006, 0.00008, 0.0001],
             "protocols": ["SAW", "GBN", "SR"]},
    "exp3": {"param": "propdelay",
             "values": [10, 30, 60, 100],
             "protocols": ["SAW", "GBN", "SR"]},
}

LOG_FILES = {"SAW": "logsaw.txt", "GBN": "loggbn.txt", "SR": "logsr.txt"}
LOG_FIELDS = ["time_ms", "errorpkts", "droppedpkts",
              "ctrlsent", "ctrlrcvd", "datasent", "datarcvd"]
METRICS = ["throughput", "utilization", "avg_time_per_pkt", "retx_overhead"]
RAW_FIELDS = (["timestamp", "experiment", "protocol", "run", "propdelay", "rate",
               "numpkt", "pktsize", "errP", "dropP", "N"] + LOG_FIELDS + METRICS)


def run_once(protocol, parameters):
    """Run the simulator once and return the 7 values of its log line."""
    cmd = ["java", "ARQ", "1", str(parameters["propdelay"]), str(parameters["rate"]),
           str(parameters["numpkt"]), str(parameters["pktsize"]),
           f"{parameters['errP']:.8f}", f"{parameters['dropP']:.8f}", protocol]
    if protocol != "SAW": # because SAW has no window size
        cmd.append(str(parameters["N"]))
    log = os.path.join(SIM_DIR, LOG_FILES[protocol])

    # delete the previous log file
    if os.path.exists(log):
        os.remove(log)

    # run the java simulator
    subprocess.run(cmd, cwd=SIM_DIR, check=True, timeout=60, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    # read the last line of the log file
    with open(log, "r") as file:
        lines = file.read().strip().splitlines()

    last_line = lines[-1]

    # Convert the 7 values into a dictionary
    values = last_line.split()
    log = {}

    for i in range(len(LOG_FIELDS)):
        log[LOG_FIELDS[i]] = float(values[i])

    return log


def compute_metrics(log, parameters):
    """Metrics as defined in the lab."""
    throughput = parameters["numpkt"] * parameters["pktsize"] / log["time_ms"] * 1000 # bytes/s
    metrics = {"throughput": throughput,
            "utilization": throughput / parameters["rate"] * 100, # %
            "avg_time_per_pkt": log["time_ms"] / parameters["numpkt"], # ms
            "retx_overhead": log["datasent"] / parameters["numpkt"]}
    return metrics


def append_raw(row):
    new_file = not os.path.exists(RAW_FILE)
    with open(RAW_FILE, "a", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=RAW_FIELDS, extrasaction="ignore")
        if new_file:
            writer.writeheader()
        writer.writerow(row)


def run_experiment(name, runs):
    exp = EXPERIMENTS[name]
    summary = []
    for protocol in exp["protocols"]:
        for value in exp["values"]:
            parameters = dict(DEFAULTS)
            parameters[exp["param"]] = value
            results = []
            for run in range(1, runs + 1):
                try:
                    print(f"  {name} {protocol} {exp['param']}={value} run {run}", flush=True)
                    log = run_once(protocol, parameters)
                except Exception as e:     # like timeout or missing Java
                    print(f"  FAILED {name} {protocol} {exp['param']}={value} run {run}: {e}")
                    continue
                metrics = compute_metrics(log, parameters)

                # Save individual results
                row = {
                    "timestamp": datetime.now().isoformat(timespec="seconds"),
                    "experiment": name,
                    "protocol": protocol,
                    "run": run
                }

                row.update(parameters)
                row.update(log)
                row.update(metrics)

                append_raw(row)
                results.append(metrics)

            # skip if all runs failed
            if not results:
                continue

            
            row = {"protocol": protocol, exp["param"]: value, "n_runs": len(results)}
            
            # compute average and standard deviation
            for metric in METRICS:
                vals = [r[metric] for r in results]
                row[metric + "_mean"] = statistics.mean(vals)
                row[metric + "_std"] = statistics.stdev(vals) if len(vals) > 1 else 0.0
            summary.append(row)
            print(f"{name} {protocol} {exp['param']}={value}: "
                  f"throughput = {row['throughput_mean']:.0f} B/s")
    
    if summary: # save summary CSV
        path = os.path.join(RESULTS_DIR, f"summary_{name}.csv")
        with open(path, "w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=list(summary[0].keys()))
            writer.writeheader()
            writer.writerows(summary)
        print(f"Summary written to {path}")


def main():
    # Read command-line arguments
    arguments = os.sys.argv[1:]

    if len(arguments) == 0:
        print("Usage: python run_experiments.py exp1 exp2 exp3")
        return

    # Default: 10 runs
    number_of_runs = 10

    if "--runs" in arguments:

        index = arguments.index("--runs")

        number_of_runs = int(arguments[index + 1])

        del arguments[index:index + 2]

    # Select experiments
    if "all" in arguments:
        experiments_to_run = list(EXPERIMENTS.keys())
    else:
        experiments_to_run = arguments

    # Check experiment names
    for name in experiments_to_run:
        if name not in EXPERIMENTS:
            print("Unknown experiment:", name)
            return

    # Create results folder
    os.makedirs(RESULTS_DIR, exist_ok=True)

    # Run selected experiments
    for name in experiments_to_run:
        run_experiment(name, number_of_runs)


if __name__ == "__main__":
    main()