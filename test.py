import subprocess
for i in range(30):
    try:
        subprocess.run(["java", "ARQ", "1", "30", "125000", "10000", "125",
                        "0.00010000", "0.00000000", "GBN", "16"],
                       cwd="sim", timeout=60, capture_output=True)
        print(i, "ok")
    except subprocess.TimeoutExpired:
        print(i, "FREEZE")