

import subprocess
import csv
import statistics
import shutil
import matplotlib.pyplot as plt
from pathlib import Path


# ============================================================
# CONFIGURATION
# ============================================================

RATE = 125000
PKTSIZE = 125
NUMPKT = 10000

PROP_DELAY = 30
ERR_P = 0.0001
DROP_P = 0.0

WINDOWS = [1, 2, 4, 8, 16, 32, 64]
RUNS = 10

# Dossiers
ROOT_DIR = Path(__file__).resolve().parent
SIM_DIR = ROOT_DIR / "sim"

LOG_FILE = SIM_DIR / "logsr.txt"

RESULTS_DIR = ROOT_DIR / "results_errp"
LOGS_DIR = RESULTS_DIR / "logs"

RESULTS_DIR.mkdir(exist_ok=True)
LOGS_DIR.mkdir(exist_ok=True)


# ============================================================
# LECTURE DU LOG JAVA
# ============================================================

def parse_log(log_path):
    """
    Format observé dans logsr.txt :

    temps  colonne2  colonne3  colonne4  colonne5  colonne6  datasent

    Exemple :
    83159 138 0 10000 10000 10138 10138

    On utilise :
    - première colonne : temps total en ms
    - dernière colonne : nombre total de paquets envoyés
    """

    if not log_path.exists():
        raise FileNotFoundError(
            f"Fichier de log introuvable : {log_path}"
        )

    lines = log_path.read_text(
        encoding="utf-8",
        errors="replace"
    ).splitlines()

    # Garder les lignes contenant exactement des valeurs numériques.
    valid_rows = []

    for line in lines:
        fields = line.split()

        if len(fields) != 7:
            continue

        try:
            values = [float(field) for field in fields]
        except ValueError:
            continue

        valid_rows.append(values)

    if not valid_rows:
        raise ValueError(
            "Aucune ligne valide trouvée dans logsr.txt.\n"
            "Format attendu : 7 colonnes numériques."
        )

    # La dernière ligne correspond au résultat le plus récent.
    row = valid_rows[-1]

    time_ms = row[0]
    datasent = row[-1]

    if time_ms <= 0:
        raise ValueError(
            f"Temps de simulation invalide : {time_ms}"
        )

    if datasent < NUMPKT:
        raise ValueError(
            f"Nombre de paquets envoyés incohérent : {datasent}"
        )

    return time_ms, datasent


# ============================================================
# EXECUTION D'UN RUN
# ============================================================

def run_one(n, run_id):

    cmd = [
        "java",
        "-cp", ".",
        "ARQ",
        "1",
        str(PROP_DELAY),
        str(RATE),
        str(NUMPKT),
        str(PKTSIZE),
        str(ERR_P),
        str(DROP_P),
        "SR",
        str(n)
    ]

    # Supprimer l'ancien log pour éviter de lire
    # les résultats d'une exécution précédente.
    if LOG_FILE.exists():
        LOG_FILE.unlink()

    print(f"    Run {run_id}/{RUNS}...")

    try:
        result = subprocess.run(
            cmd,
            cwd=SIM_DIR,
            capture_output=True,
            text=True,
            timeout=300
        )

    except subprocess.TimeoutExpired:
        raise RuntimeError(
            f"Le simulateur a dépassé 300 secondes "
            f"pour N={n}, run={run_id}."
        )

    if result.returncode != 0:
        raise RuntimeError(
            f"Erreur Java pour N={n}, run={run_id}:\n"
            f"{result.stderr}\n{result.stdout}"
        )

    if not LOG_FILE.exists():
        raise FileNotFoundError(
            f"Java n'a pas créé le fichier : {LOG_FILE}"
        )

    # Sauvegarder le log de cette exécution.
    saved_log = LOGS_DIR / f"N{n}_run{run_id}.txt"
    shutil.copy2(LOG_FILE, saved_log)

    # Extraire les métriques.
    time_ms, datasent = parse_log(saved_log)

    # Throughput utile en Bytes/s.
    throughput = (
        NUMPKT * PKTSIZE / time_ms
    ) * 1000

    # Nombre de retransmissions.
    retransmissions = datasent - NUMPKT

    # Facteur de surcharge dû aux retransmissions.
    retx_overhead = datasent / NUMPKT

    return {
        "N": n,
        "run": run_id,
        "time_ms": time_ms,
        "throughput_Bps": throughput,
        "datasent": datasent,
        "retransmissions": retransmissions,
        "retx_overhead": retx_overhead
    }


# ============================================================
# CALCUL DES MOYENNES ET ECARTS-TYPES
# ============================================================

def calculate_summary(all_results):

    metrics = [
        "time_ms",
        "throughput_Bps",
        "datasent",
        "retransmissions",
        "retx_overhead"
    ]

    summary = []

    for n in WINDOWS:

        group = [
            result for result in all_results
            if result["N"] == n
        ]

        if len(group) != RUNS:
            raise ValueError(
                f"N={n} : {len(group)} runs trouvés "
                f"au lieu de {RUNS}."
            )

        row = {"N": n}

        for metric in metrics:

            values = [
                result[metric] for result in group
            ]

            row[f"{metric}_mean"] = statistics.mean(values)

            row[f"{metric}_std"] = statistics.stdev(values)

        summary.append(row)

    return summary


# ============================================================
# SAUVEGARDE CSV
# ============================================================

def save_csv(all_results, summary):

    raw_csv = RESULTS_DIR / "raw_results.csv"

    with open(raw_csv, "w", newline="", encoding="utf-8") as f:

        writer = csv.DictWriter(
            f,
            fieldnames=all_results[0].keys()
        )

        writer.writeheader()
        writer.writerows(all_results)

    summary_csv = RESULTS_DIR / "summary.csv"

    with open(summary_csv, "w", newline="", encoding="utf-8") as f:

        writer = csv.DictWriter(
            f,
            fieldnames=summary[0].keys()
        )

        writer.writeheader()
        writer.writerows(summary)


# ============================================================
# AFFICHAGE DES RESULTATS
# ============================================================

def display_summary(summary):

    print("\n========================================")
    print(" AVERAGE RESULTS")
    print("========================================")

    print(
        f"{'N':>4} | "
        f"{'Throughput (B/s)':>23} | "
        f"{'Retx overhead':>20} | "
        f"{'Time (ms)':>18}"
    )

    print("-" * 78)

    for row in summary:

        print(
            f"{row['N']:>4} | "
            f"{row['throughput_Bps_mean']:>10.2f} +/- "
            f"{row['throughput_Bps_std']:<9.2f} | "
            f"{row['retx_overhead_mean']:>8.4f} +/- "
            f"{row['retx_overhead_std']:<8.4f} | "
            f"{row['time_ms_mean']:>8.2f} +/- "
            f"{row['time_ms_std']:<8.2f}"
        )


# ============================================================
# GRAPHIQUES
# ============================================================

def create_graphs(summary):

    ns = [row["N"] for row in summary]

    # --------------------------------------------------------
    # 1. Throughput moyen
    # --------------------------------------------------------

    tp_mean = [
        row["throughput_Bps_mean"] for row in summary
    ]

    tp_std = [
        row["throughput_Bps_std"] for row in summary
    ]

    plt.figure(figsize=(8, 5))

    plt.errorbar(
        ns,
        tp_mean,
        yerr=tp_std,
        marker="o",
        capsize=5
    )

    plt.xscale("log", base=2)
    plt.xticks(ns, ns)

    plt.xlabel("Window size N")
    plt.ylabel("Average throughput (Bytes/s)")
    plt.title("SR Throughput vs Window Size (errP = 0.0001)")

    plt.grid(True)
    plt.tight_layout()

    plt.savefig(
        RESULTS_DIR / "throughput.png",
        dpi=300
    )

    # --------------------------------------------------------
    # 2. Retransmission overhead moyen
    # --------------------------------------------------------

    retx_mean = [
        row["retx_overhead_mean"] for row in summary
    ]

    retx_std = [
        row["retx_overhead_std"] for row in summary
    ]

    plt.figure(figsize=(8, 5))

    plt.errorbar(
        ns,
        retx_mean,
        yerr=retx_std,
        marker="o",
        capsize=5
    )

    plt.xscale("log", base=2)
    plt.xticks(ns, ns)

    plt.xlabel("Window size N")
    plt.ylabel("Retransmission overhead")
    plt.title("SR Retransmission Overhead vs Window Size")

    plt.grid(True)
    plt.tight_layout()

    plt.savefig(
        RESULTS_DIR / "retransmission_overhead.png",
        dpi=300
    )

    # --------------------------------------------------------
    # 3. Temps moyen de simulation
    # --------------------------------------------------------

    time_mean = [
        row["time_ms_mean"] for row in summary
    ]

    time_std = [
        row["time_ms_std"] for row in summary
    ]

    plt.figure(figsize=(8, 5))

    plt.errorbar(
        ns,
        time_mean,
        yerr=time_std,
        marker="o",
        capsize=5
    )

    plt.xscale("log", base=2)
    plt.xticks(ns, ns)

    plt.xlabel("Window size N")
    plt.ylabel("Average simulation time (ms)")
    plt.title("SR Simulation Time vs Window Size")

    plt.grid(True)
    plt.tight_layout()

    plt.savefig(
        RESULTS_DIR / "simulation_time.png",
        dpi=300
    )

    plt.show()


# ============================================================
# EXPERIMENT PRINCIPAL
# ============================================================

def main():

    if not SIM_DIR.exists():
        raise FileNotFoundError(
            f"Le dossier du simulateur est introuvable : {SIM_DIR}"
        )

    all_results = []

    print("\n========================================")
    print(" SR EXPERIMENT - errP = 0.0001")
    print("========================================")

    print(f"Propagation delay : {PROP_DELAY} ms")
    print(f"Packet error rate : {ERR_P}")
    print(f"Number of packets : {NUMPKT}")
    print(f"Runs per window   : {RUNS}")

    # Parcourir les tailles de fenêtre.
    for n in WINDOWS:

        print(f"\nTesting window N = {n}")

        for run_id in range(1, RUNS + 1):

            result = run_one(n, run_id)

            all_results.append(result)

            print(
                f"        Throughput: "
                f"{result['throughput_Bps']:.2f} B/s | "
                f"Retransmissions: "
                f"{result['retransmissions']} | "
                f"Retx overhead: "
                f"{result['retx_overhead']:.4f}"
            )

    # Calcul des statistiques.
    summary = calculate_summary(all_results)

    # Sauvegarde des données.
    save_csv(all_results, summary)

    # Affichage des moyennes.
    display_summary(summary)

    # Création des graphiques.
    create_graphs(summary)

    print("\n========================================")
    print(" EXPERIMENT COMPLETED")
    print("========================================")

    print(f"Results directory: {RESULTS_DIR}")
    print("Files generated:")
    print(" - raw_results.csv")
    print(" - summary.csv")
    print(" - throughput.png")
    print(" - retransmission_overhead.png")
    print(" - simulation_time.png")


if __name__ == "__main__":
    main()

