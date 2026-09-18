import subprocess
import requests

TARGET_CONTAINER = "target-app"
BASE_URL = "http://localhost:8000"

def run_cmd(cmd_list):
    res = subprocess.run(cmd_list, capture_output=True, text=True)
    return res.returncode == 0, res.stdout.strip()

# --- FAULT 1: CRASH ---
def inject_crash():
    print(f"[FAULT: CRASH] Sending kill -9 to PID 1 inside '{TARGET_CONTAINER}'...")
    subprocess.run(["docker", "exec", TARGET_CONTAINER, "kill", "-9", "1"], capture_output=True)

def teardown_crash():
    run_cmd(["docker", "start", TARGET_CONTAINER])

# --- FAULT 2: MEMORY LIMIT (OOM SPIKE) ---
def inject_memory_limit():
    print(f"[FAULT: MEMORY] Capping '{TARGET_CONTAINER}' RAM to 6MB and triggering allocation...")
    # Cap to 6MB
    run_cmd(["docker", "update", "--memory", "6m", "--memory-swap", "6m", TARGET_CONTAINER])
    try:
        requests.get(f"{BASE_URL}/stress-mem", timeout=1.5)
    except requests.exceptions.RequestException:
        print("[FAULT: MEMORY] Container hit OOM condition.")

def teardown_memory_limit():
    print("[CLEANUP: MEMORY] Removing memory caps (allocating 512MB)...")
    run_cmd(["docker", "update", "--memory", "512m", "--memory-swap", "512m", TARGET_CONTAINER])
    # Ensure it comes back up if it was stuck in a crash loop
    run_cmd(["docker", "start", TARGET_CONTAINER])

# --- FAULT 3: LATENCY ---
def inject_latency():
    print(f"[FAULT: LATENCY] Injecting 0.35s delay...")
    try:
        requests.post(f"{BASE_URL}/set-latency?delay=0.35", timeout=2.0)
    except requests.exceptions.RequestException as e:
        print(f"[ERROR] Could not set latency: {e}")

def teardown_latency():
    print("[CLEANUP: LATENCY] Resetting delay to 0.0s...")
    try:
        requests.post(f"{BASE_URL}/set-latency?delay=0.0", timeout=2.0)
    except requests.exceptions.RequestException:
        pass