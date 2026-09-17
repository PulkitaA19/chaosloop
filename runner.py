import os
import json
import time
import argparse
import subprocess
from datetime import datetime
import requests
import faults
import reporter

TARGET_CONTAINER = "target-app"
HEALTH_URL = "http://localhost:8000/health"
POLL_INTERVAL_SECONDS = 0.5
MAX_RECOVERY_WAIT_SECONDS = 25.0
REQUEST_TIMEOUT_SECONDS = 1.0
RESULTS_FILE = "results.json"

def run_command(cmd_list):
    res = subprocess.run(cmd_list, capture_output=True, text=True)
    return res.returncode == 0, res.stdout.strip()

def get_container_info():
    _, out = run_command([
        "docker", "inspect", TARGET_CONTAINER,
        "--format", "{{.State.Status}},{{.RestartCount}}"
    ])
    parts = out.split(",")
    if len(parts) == 2:
        return parts[0].strip(), int(parts[1].strip())
    return "unknown", 0

def check_health():
    t0 = time.time()
    try:
        res = requests.get(HEALTH_URL, timeout=REQUEST_TIMEOUT_SECONDS)
        lat = round((time.time() - t0) * 1000, 2)
        return res.status_code == 200, lat
    except requests.exceptions.RequestException:
        lat = round((time.time() - t0) * 1000, 2)
        return False, lat

def append_result(record):
    records = []
    if os.path.exists(RESULTS_FILE):
        try:
            with open(RESULTS_FILE, "r") as f:
                records = json.load(f)
        except json.JSONDecodeError:
            records = []

    records.append(record)
    with open(RESULTS_FILE, "w") as f:
        json.dump(records, f, indent=2)
    print(f"[TELEMETRY] Run recorded in {RESULTS_FILE}")

def main():
    parser = argparse.ArgumentParser(description="ChaosLoop - Mini Resilience Tester")
    parser.add_argument("--fault", choices=["crash", "memory", "latency"], default="crash",
                        help="Fault type to inject (default: crash)")
    parser.add_argument("--summarize", action="store_true",
                        help="Generate an LLM incident summary using Groq after run")
    args = parser.parse_args()

    print(f"\n==========================================")
    print(f"  CHAOS TEST: {args.fault.upper()}")
    print(f"==========================================")

    is_up, baseline_lat = check_health()
    if not is_up:
        print("[PRE-FLIGHT] Service unreachable. Attempting boot...")
        run_command(["docker", "start", TARGET_CONTAINER])
        time.sleep(2.0)
        is_up, baseline_lat = check_health()
        if not is_up:
            print("[ABORT] Pre-flight failed. Exiting.")
            return

    initial_status, initial_restarts = get_container_info()
    print(f"[PRE-FLIGHT] Baseline OK | Latency: {baseline_lat}ms | Restarts: {initial_restarts}")

    start_iso = datetime.now().isoformat()
    recovered = False
    recovery_time_s = None
    poll_records = []

    try:
        if args.fault == "crash":
            faults.inject_crash()
            start_poll = time.time()
            while (time.time() - start_poll) < MAX_RECOVERY_WAIT_SECONDS:
                time.sleep(POLL_INTERVAL_SECONDS)
                elapsed = round(time.time() - start_poll, 2)
                up, lat = check_health()
                status, restarts = get_container_info()
                poll_records.append({"elapsed_s": elapsed, "healthy": up, "latency_ms": lat, "status": status})

                if up:
                    recovery_time_s = elapsed
                    recovered = True
                    print(f"[RECOVERY] Restored 200 OK after {recovery_time_s}s! (restarts: {restarts})")
                    break
                else:
                    print(f"[POLL] +{elapsed}s | Down | Status: {status}")

        elif args.fault == "memory":
            faults.inject_memory_limit()
            for _ in range(3):
                time.sleep(1.0)
                up, lat = check_health()
                status, _ = get_container_info()
                poll_records.append({"phase": "stress", "healthy": up, "latency_ms": lat, "status": status})
                print(f"[POLL] Under pressure: {'Up' if up else 'Down'} | Status: {status}")

            print("[ACTION] Lifting memory limit to measure revival...")
            faults.teardown_memory_limit()
            start_poll = time.time()

            while (time.time() - start_poll) < MAX_RECOVERY_WAIT_SECONDS:
                time.sleep(POLL_INTERVAL_SECONDS)
                elapsed = round(time.time() - start_poll, 2)
                up, lat = check_health()
                status, restarts = get_container_info()
                poll_records.append({"phase": "revival", "elapsed_s": elapsed, "healthy": up, "latency_ms": lat, "status": status})

                if up:
                    recovery_time_s = elapsed
                    recovered = True
                    print(f"[RECOVERY] Revived after {recovery_time_s}s! (restarts: {restarts})")
                    break
                else:
                    print(f"[POLL] +{elapsed}s | Reviving... | Status: {status}")

        elif args.fault == "latency":
            faults.inject_latency()
            for _ in range(3):
                time.sleep(1.0)
                _, lat = check_health()
                poll_records.append({"phase": "degraded", "healthy": True, "latency_ms": lat})
                print(f"[POLL] Degraded Latency: {lat}ms")

            print("[ACTION] Removing delay to verify normalization...")
            faults.teardown_latency()
            start_poll = time.time()

            while (time.time() - start_poll) < MAX_RECOVERY_WAIT_SECONDS:
                time.sleep(POLL_INTERVAL_SECONDS)
                elapsed = round(time.time() - start_poll, 2)
                up, lat = check_health()
                poll_records.append({"phase": "recovery", "elapsed_s": elapsed, "healthy": up, "latency_ms": lat})

                if up and lat < 100.0:
                    recovery_time_s = elapsed
                    recovered = True
                    print(f"[RECOVERY] Latency normalized to {lat}ms in {recovery_time_s}s!")
                    break
                else:
                    print(f"[POLL] +{elapsed}s | Normalizing... ({lat}ms)")

    finally:
        print("\n--- Running Final Teardown Safety Sweep ---")
        if args.fault == "crash":
            faults.teardown_crash()
        elif args.fault == "memory":
            faults.teardown_memory_limit()
        elif args.fault == "latency":
            faults.teardown_latency()

        time.sleep(1.0)
        final_up, final_lat = check_health()
        final_status, final_restarts = get_container_info()
        print(f"[TEARDOWN COMPLETE] Health: {final_up} | Restarts Delta: {final_restarts - initial_restarts}\n")

        report = {
            "timestamp": start_iso,
            "target": TARGET_CONTAINER,
            "fault_type": args.fault,
            "baseline_latency_ms": baseline_lat,
            "recovered": recovered,
            "recovery_time_seconds": recovery_time_s,
            "initial_restarts": initial_restarts,
            "final_restarts": final_restarts,
            "restart_delta": final_restarts - initial_restarts,
            "polls_taken": len(poll_records),
            "final_health_status": "healthy" if final_up else "unhealthy"
        }
        append_result(report)

        if args.summarize:
            reporter.generate_summary(report)

if __name__ == "__main__":
    main()