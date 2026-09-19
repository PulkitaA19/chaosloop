import os
import json
from groq import Groq

RESULTS_FILE = "results.json"

def get_latest_result():
    if not os.path.exists(RESULTS_FILE):
        return None
    try:
        with open(RESULTS_FILE, "r") as f:
            records = json.load(f)
            return records[-1] if records else None
    except (json.JSONDecodeError, IndexError):
        return None

def generate_summary(record=None):
    if not record:
        record = get_latest_result()

    if not record:
        print("[REPORTER] No test records found in results.json.")
        return

    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        print("\n[GROQ API] Notice: GROQ_API_KEY environment variable not detected.")
        print("[FALLBACK] Raw Telemetry Summary:")
        print(f" - Target: {record.get('target')}")
        print(f" - Fault Injected: {record.get('fault_type')}")
        print(f" - Recovered: {record.get('recovered')} (in {record.get('recovery_time_seconds')}s)")
        print(f" - Container Restarts Delta: {record.get('restart_delta')}")
        print(f" - Final Health: {record.get('final_health_status')}\n")
        return

    client = Groq(api_key=api_key)

    prompt = f"""You are a site reliability engineering (SRE) assistant.
Write exactly a 3-sentence plain-English incident post-mortem summary based solely on this telemetry:

- Target Container: {record.get('target')}
- Fault Type: {record.get('fault_type')}
- Baseline Latency: {record.get('baseline_latency_ms')} ms
- Recovered: {record.get('recovered')}
- Recovery Time: {record.get('recovery_time_seconds')} seconds
- Container Restart Delta: {record.get('restart_delta')}
- Final State: {record.get('final_health_status')}

Rules:
1. Exactly 3 sentences.
2. State what happened, the recovery duration/mechanics, and an assessment of whether resilience behavior was acceptable."""

    try:
        chat_completion = client.chat.completions.create(
            messages=[
                {"role": "system", "content": "You write clear, objective, concise SRE incident summaries."},
                {"role": "user", "content": prompt}
            ],
            model="qwen/qwen3.8-27b",
            temperature=0.2,
            max_tokens=150
        )
        summary = chat_completion.choices[0].message.content.strip()

        print("\n==========================================")
        print("  LLM INCIDENT REPORT (Groq / Llama 3.1)")
        print("==========================================")
        print(summary)
        print("==========================================\n")

    except Exception as e:
        print(f"[REPORTER ERROR] Failed to generate Groq summary: {e}")

if __name__ == "__main__":
    generate_summary()