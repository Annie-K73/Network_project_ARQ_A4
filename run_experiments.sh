
#!/usr/bin/env bash
#
# Run the Java ARQ simulator for several experiments.
#
# Usage:
#   ./run_experiments.sh exp1 exp2 exp3
#   ./run_experiments.sh all
#   ./run_experiments.sh exp1 --runs 2
#
# Bash/WSL translation of the original Python script.
# Simulation parameters, Java arguments, log parsing,
# metrics and statistics follow the original implementation.

export LC_ALL=C

# ------------------------------------------------------------
# DIRECTORIES
# ------------------------------------------------------------

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
SIM_DIR="$ROOT/sim"
RESULTS_DIR="$ROOT/results_wsl"
RAW_FILE="$RESULTS_DIR/raw_runs_wsl.csv"

# ------------------------------------------------------------
# DEFAULT PARAMETERS
# ------------------------------------------------------------

DEFAULT_PROPDELAY=30
DEFAULT_RATE=125000
DEFAULT_NUMPKT=10000
DEFAULT_PKTSIZE=125
DEFAULT_ERRP=0.0001
DEFAULT_DROPP=0
DEFAULT_N=8

# ------------------------------------------------------------
# EXPERIMENT DEFINITIONS
# ------------------------------------------------------------

EXP1_VALUES=(1 2 4 8 16 32 64)
EXP1_PROTOCOLS=(GBN SR)

EXP2_VALUES=(0 0.00002 0.00004 0.00006 0.00008 0.0001)
EXP2_PROTOCOLS=(SAW GBN SR)

EXP3_VALUES=(10 30 60 100)
EXP3_PROTOCOLS=(SAW GBN SR)

LOG_FIELDS=(
    time_ms errorpkts droppedpkts
    ctrlsent ctrlrcvd datasent datarcvd
)

METRICS=(
    throughput utilization avg_time_per_pkt retx_overhead
)

RUNS=10

# ------------------------------------------------------------
# CSV WRITER
# ------------------------------------------------------------

# Write one CSV row, quoting fields as Python csv.DictWriter does.
write_csv_row() {
    local file="$1"
    shift

    local first=1
    local field

    for field in "$@"; do
        field="${field//\"/\"\"}"

        if (( first )); then
            first=0
        else
            printf ',' >> "$file"
        fi

        printf '"%s"' "$field" >> "$file"
    done

    printf '\n' >> "$file"
}

# ------------------------------------------------------------
# RAW CSV
# ------------------------------------------------------------

initialize_raw_csv() {
    if [[ ! -f "$RAW_FILE" ]]; then
        write_csv_row "$RAW_FILE" \
            timestamp experiment protocol run \
            propdelay rate numpkt pktsize errP dropP N \
            time_ms errorpkts droppedpkts ctrlsent ctrlrcvd \
            datasent datarcvd throughput utilization \
            avg_time_per_pkt retx_overhead
    fi
}

append_raw() {
    local timestamp="$1"
    local experiment="$2"
    local protocol="$3"
    local run_number="$4"

    local propdelay="$5"
    local rate="$6"
    local numpkt="$7"
    local pktsize="$8"
    local errP="$9"
    local dropP="${10}"
    local N="${11}"

    local time_ms="${12}"
    local errorpkts="${13}"
    local droppedpkts="${14}"
    local ctrlsent="${15}"
    local ctrlrcvd="${16}"
    local datasent="${17}"
    local datarcvd="${18}"

    local throughput="${19}"
    local utilization="${20}"
    local avg_time="${21}"
    local retx_overhead="${22}"

    write_csv_row "$RAW_FILE" \
        "$timestamp" "$experiment" "$protocol" "$run_number" \
        "$propdelay" "$rate" "$numpkt" "$pktsize" \
        "$errP" "$dropP" "$N" \
        "$time_ms" "$errorpkts" "$droppedpkts" \
        "$ctrlsent" "$ctrlrcvd" "$datasent" "$datarcvd" \
        "$throughput" "$utilization" "$avg_time" "$retx_overhead"
}

# ------------------------------------------------------------
# RUN JAVA SIMULATOR ONCE
# ------------------------------------------------------------

run_once() {
    local protocol="$1"
    local propdelay="$2"
    local rate="$3"
    local numpkt="$4"
    local pktsize="$5"
    local errP="$6"
    local dropP="$7"
    local N="$8"

    local log_file
    local last_line
    local status

    case "$protocol" in
        SAW) log_file="logsaw.txt" ;;
        GBN) log_file="loggbn.txt" ;;
        SR)  log_file="logsr.txt" ;;
        *)
            echo "Unknown protocol: $protocol" >&2
            return 1
            ;;
    esac

    # Format probabilities exactly like the Python f-string.
    local errP_formatted dropP_formatted
    printf -v errP_formatted "%.8f" "$errP"
    printf -v dropP_formatted "%.8f" "$dropP"

    # Build exactly the same Java command as the Python script.
    local -a cmd=(
        java -cp . ARQ 1
        "$propdelay"
        "$rate"
        "$numpkt"
        "$pktsize"
        "$errP_formatted"
        "$dropP_formatted"
        "$protocol"
    )

    # SAW has no window-size argument.
    if [[ "$protocol" != "SAW" ]]; then
        cmd+=("$N")
    fi

    local log="$SIM_DIR/$log_file"

    # Delete the previous log file.
    if [[ -f "$log" ]]; then
        rm "$log" || return 1
    fi

    # Run Java from SIM_DIR, exactly as subprocess.run(cwd=SIM_DIR).

    if (
        cd "$SIM_DIR" &&
        timeout 60s "${cmd[@]}"
    ); then
        :
    else
        status=$?
        if (( status == 124 )); then
            echo "  FAILED: Java simulator timed out after 60 seconds."
        else
            echo "  FAILED: Java simulator returned status $status."
        fi
        return 1
    fi

    # Read the last non-empty line, like:
    # file.read().strip().splitlines()[-1]
    if [[ ! -f "$log" ]]; then
        echo "  FAILED: log file not created: $log_file"
        return 1
    fi

    last_line="$(awk 'NF { line=$0 } END { print line }' "$log")"

    if [[ -z "$last_line" ]]; then
        echo "  FAILED: empty log file: $log_file"
        return 1
    fi

    # Python uses split() and reads the first seven values.
    local -a values
    read -r -a values <<< "$last_line"

    if (( ${#values[@]} < 7 )); then
        echo "  FAILED: log line contains fewer than 7 values:"
        echo "  $last_line"
        return 1
    fi

    # Return the seven log values through global variables.
    TIME_MS="${values[0]}"
    ERRORPKTS="${values[1]}"
    DROPPEDPKTS="${values[2]}"
    CTRLSENT="${values[3]}"
    CTRLRCVD="${values[4]}"
    DATASENT="${values[5]}"
    DATARCV="${values[6]}"

    return 0
}

# ------------------------------------------------------------
# COMPUTE METRICS
# ------------------------------------------------------------

compute_metrics() {
    local numpkt="$1"
    local pktsize="$2"
    local rate="$3"

    # Same formulas as the original Python implementation.
    THROUGHPUT="$(
        awk -v n="$numpkt" -v s="$pktsize" -v t="$TIME_MS" \
            'BEGIN { print n * s / t * 1000 }'
    )"

    UTILIZATION="$(
        awk -v t="$THROUGHPUT" -v r="$rate" \
            'BEGIN { print t / r * 100 }'
    )"

    AVG_TIME="$(
        awk -v t="$TIME_MS" -v n="$numpkt" \
            'BEGIN { print t / n }'
    )"

    RETX_OVERHEAD="$(
        awk -v d="$DATASENT" -v n="$numpkt" \
            'BEGIN { print d / n }'
    )"
}

# ------------------------------------------------------------
# MEAN AND SAMPLE STANDARD DEVIATION
# ------------------------------------------------------------

# Receives the metric values as arguments.
# Equivalent to statistics.mean() and statistics.stdev().
calculate_statistics() {
    printf '%s\n' "$@" |
        awk '
            {
                values[NR] = $1
                sum += $1
            }
            END {
                n = NR

                if (n == 0) {
                    print "0,0"
                    exit
                }

                mean = sum / n
                variance = 0

                for (i = 1; i <= n; i++) {
                    variance += (values[i] - mean) ^ 2
                }

                if (n > 1) {
                    std = sqrt(variance / (n - 1))
                } else {
                    std = 0
                }

                printf "%.17g,%.17g\n", mean, std
            }
        '
}

# ------------------------------------------------------------
# RUN ONE EXPERIMENT
# ------------------------------------------------------------

run_experiment() {
    local name="$1"
    local runs="$2"

    local parameter
    local -a values
    local -a protocols

    case "$name" in
        exp1)
            parameter="N"
            values=("${EXP1_VALUES[@]}")
            protocols=("${EXP1_PROTOCOLS[@]}")
            ;;
        exp2)
            parameter="errP"
            values=("${EXP2_VALUES[@]}")
            protocols=("${EXP2_PROTOCOLS[@]}")
            ;;
        exp3)
            parameter="propdelay"
            values=("${EXP3_VALUES[@]}")
            protocols=("${EXP3_PROTOCOLS[@]}")
            ;;
        *)
            echo "Unknown experiment: $name"
            return 1
            ;;
    esac

    local summary_file="$RESULTS_DIR/summary_${name}_wsl.csv"
    local summary_tmp="$RESULTS_DIR/.summary_${name}_$$.tmp"
    local summary_count=0

    local protocol value run_number
    local propdelay rate numpkt pktsize errP dropP N
    local timestamp

    local -a throughput_values
    local -a utilization_values
    local -a avg_time_values
    local -a retx_values

    local stats
    local mean
    local std

    echo
    echo "============================================================"
    echo "Starting $name"
    echo "Parameter: $parameter"
    echo "Repetitions: $runs"
    echo "============================================================"

    for protocol in "${protocols[@]}"; do
        for value in "${values[@]}"; do

            # Reset all parameters to their original defaults
            # for every configuration.
            propdelay="$DEFAULT_PROPDELAY"
            rate="$DEFAULT_RATE"
            numpkt="$DEFAULT_NUMPKT"
            pktsize="$DEFAULT_PKTSIZE"
            errP="$DEFAULT_ERRP"
            dropP="$DEFAULT_DROPP"
            N="$DEFAULT_N"

            # Change only the parameter being tested.
            case "$parameter" in
                N) N="$value" ;;
                errP) errP="$value" ;;
                propdelay) propdelay="$value" ;;
            esac

            throughput_values=()
            utilization_values=()
            avg_time_values=()
            retx_values=()

            for ((run_number=1; run_number<=runs; run_number++)); do

                echo "  $name $protocol $parameter=$value run $run_number"

                # Same behavior as the Python try/except:
                # a failed run is reported and the next one is attempted.
                if ! run_once "$protocol" \
                    "$propdelay" "$rate" "$numpkt" "$pktsize" \
                    "$errP" "$dropP" "$N"; then
                    echo "  FAILED $name $protocol $parameter=$value run $run_number"
                    continue
                fi

                compute_metrics "$numpkt" "$pktsize" "$rate"

                timestamp="$(date '+%Y-%m-%dT%H:%M:%S')"

                # Save individual results.
                append_raw \
                    "$timestamp" "$name" "$protocol" "$run_number" \
                    "$propdelay" "$rate" "$numpkt" "$pktsize" \
                    "$errP" "$dropP" "$N" \
                    "$TIME_MS" "$ERRORPKTS" "$DROPPEDPKTS" \
                    "$CTRLSENT" "$CTRLRCVD" "$DATASENT" "$DATARCV" \
                    "$THROUGHPUT" "$UTILIZATION" \
                    "$AVG_TIME" "$RETX_OVERHEAD"

                throughput_values+=("$THROUGHPUT")
                utilization_values+=("$UTILIZATION")
                avg_time_values+=("$AVG_TIME")
                retx_values+=("$RETX_OVERHEAD")
            done

            local n_runs="${#throughput_values[@]}"

            # Skip this configuration if every run failed.
            if (( n_runs == 0 )); then
                continue
            fi

            # Create the summary header only when there is data.
            if (( summary_count == 0 )); then
                write_csv_row "$summary_tmp" \
                    protocol "$parameter" n_runs \
                    throughput_mean throughput_std \
                    utilization_mean utilization_std \
                    avg_time_per_pkt_mean avg_time_per_pkt_std \
                    retx_overhead_mean retx_overhead_std
            fi

            # Calculate mean and sample standard deviation.
            stats="$(calculate_statistics "${throughput_values[@]}")"
            IFS=',' read -r throughput_mean throughput_std <<< "$stats"

            stats="$(calculate_statistics "${utilization_values[@]}")"
            IFS=',' read -r utilization_mean utilization_std <<< "$stats"

            stats="$(calculate_statistics "${avg_time_values[@]}")"
            IFS=',' read -r avg_mean avg_std <<< "$stats"

            stats="$(calculate_statistics "${retx_values[@]}")"
            IFS=',' read -r retx_mean retx_std <<< "$stats"

            # One summary row per protocol/parameter value,
            # exactly like the original Python script.
            write_csv_row "$summary_tmp" \
                "$protocol" "$value" "$n_runs" \
                "$throughput_mean" "$throughput_std" \
                "$utilization_mean" "$utilization_std" \
                "$avg_mean" "$avg_std" \
                "$retx_mean" "$retx_std"

            ((summary_count+=1))

            printf '%s %s %s=%s: throughput = %.0f B/s\n' \
                "$name" "$protocol" "$parameter" "$value" \
                "$throughput_mean"
        done
    done

    # The original Python script writes a summary only if at least
    # one configuration has successful runs.
    if (( summary_count > 0 )); then
        mv "$summary_tmp" "$summary_file"
        echo "Summary written to $summary_file"
    else
        rm -f "$summary_tmp"
    fi
}

# ------------------------------------------------------------
# MAIN
# ------------------------------------------------------------

main() {
    local -a arguments=("$@")
    local -a experiments_to_run=()

    if (( $# == 0 )); then
        echo "Usage: $0 exp1 exp2 exp3  # or: all"
        return 0
    fi

    # Parse --runs.
    local i=0
    while (( i < ${#arguments[@]} )); do
        if [[ "${arguments[$i]}" == "--runs" ]]; then
            if (( i + 1 >= ${#arguments[@]} )); then
                echo "ERROR: --runs requires a number."
                return 1
            fi

            RUNS="${arguments[$((i + 1))]}"

            if [[ ! "$RUNS" =~ ^[0-9]+$ ]] || (( RUNS < 1 )); then
                echo "ERROR: --runs must be a positive integer."
                return 1
            fi

            unset 'arguments[i]' 'arguments[i+1]'
            arguments=("${arguments[@]}")
            i=0
            continue
        fi

        ((i+=1))
    done

    # Select experiments.
    local arg
    local has_all=0

    for arg in "${arguments[@]}"; do
        if [[ "$arg" == "all" ]]; then
            has_all=1
            break
        fi
    done

    if (( has_all )); then
        experiments_to_run=(exp1 exp2 exp3)
    else
        experiments_to_run=("${arguments[@]}")
    fi

    # Check experiment names.
    for arg in "${experiments_to_run[@]}"; do
        case "$arg" in
            exp1|exp2|exp3) ;;
            *)
                echo "Unknown experiment: $arg"
                return 1
                ;;
        esac
    done

    # Check required files and commands.
    if ! command -v java >/dev/null 2>&1; then
        echo "ERROR: Java is not installed or not in PATH."
        return 1
    fi

    if ! command -v timeout >/dev/null 2>&1; then
        echo "ERROR: timeout command not found."
        return 1
    fi

    if [[ ! -d "$SIM_DIR" ]]; then
        echo "ERROR: Simulator directory not found: $SIM_DIR"
        return 1
    fi

    if [[ ! -f "$SIM_DIR/ARQ.class" ]]; then
        echo "ERROR: ARQ.class not found in $SIM_DIR"
        return 1
    fi

    mkdir -p "$RESULTS_DIR" || return 1
    initialize_raw_csv

    echo "ARQ EXPERIMENT RUNNER"
    echo "Project directory: $ROOT"
    echo "Simulator directory: $SIM_DIR"
    echo "Results directory: $RESULTS_DIR"
    echo "Runs per configuration: $RUNS"

    # Run selected experiments sequentially.
    for arg in "${experiments_to_run[@]}"; do
        run_experiment "$arg" "$RUNS" || return 1
    done
}

main "$@"

