import time
import requests

TARGET_URL = "http://localhost:8000/health"
POLL_INTERVAL_SECONDS = 1.0
REQUEST_TIMEOUT_SECONDS = 2.0

def probe_health(url, max_checks=5):
    print(f"Starting health probe against {url} ({max_checks} checks)...")

    for check_num in range(1, max_checks + 1):
        t0 = time.time()
        try:
            response = requests.get(url, timeout=REQUEST_TIMEOUT_SECONDS)
            latency_ms = round((time.time() - t0) * 1000, 2)

            if response.status_code == 200:
                data = response.json()
                print(f"[Check {check_num}] SUCCESS (200 OK) | Latency: {latency_ms}ms | Uptime: {data.get('uptime_seconds')}s")
            else:
                print(f"[Check {check_num}] UNHEALTHY | Status Code: {response.status_code} | Latency: {latency_ms}ms")

        except requests.exceptions.RequestException as error:
            latency_ms = round((time.time() - t0) * 1000, 2)
            print(f"[Check {check_num}] FAILED | Latency: {latency_ms}ms | Error: {type(error).__name__}")

        time.sleep(POLL_INTERVAL_SECONDS)

if __name__ == "__main__":
    probe_health(TARGET_URL)