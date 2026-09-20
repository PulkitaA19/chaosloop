<div align="center">

# 🔥 ChaosLoop

### Break it on purpose. Measure the recovery. Let AI write the post-mortem.

A lightweight, CLI-driven **chaos engineering** tool built in Python that injects real faults into a Dockerized service, measures how fast it recovers, and generates a plain-English incident summary using an LLM.

![Python](https://img.shields.io/badge/Python-3.10+-3776AB?style=for-the-badge&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white)
![Docker](https://img.shields.io/badge/Docker-2496ED?style=for-the-badge&logo=docker&logoColor=white)
![Groq](https://img.shields.io/badge/Groq_API-F55036?style=for-the-badge&logoColor=white)
![Platform](https://img.shields.io/badge/Windows%20%7C%20macOS%20%7C%20Linux-lightgrey?style=for-the-badge)

[Why](#-why-chaosloop) • [Architecture](#-architecture) • [Faults](#-the-three-faults) • [Quick Start](#-quick-start) • [Lifecycle](#-how-an-experiment-runs) • [Design Choices](#-design-decisions)

</div>

---

## 💡 Why ChaosLoop?

Unit tests prove your code works when everything goes **right**. Chaos testing proves your infrastructure recovers when things go **wrong**.

Popular tools like Chaos Mesh or Gremlin need Kubernetes clusters, sidecar proxies, or paid accounts. ChaosLoop brings the same core idea to a simple, local setup that runs with just Docker and Python.

| ✅ What it does | 📌 How |
|---|---|
| **Verifies supervisor policies** | Confirms Docker's `--restart always` really revives a dead process |
| **Tests resource limits** | Starves the app of RAM using Linux cgroups |
| **Automates triage** | Captures recovery times as JSON and turns them into an SRE-style summary |

---

## 🏗️ Architecture

The project separates the **target workload** from the **chaos control plane**.

```mermaid
flowchart TD
    subgraph CP["🎮 Chaos Control Plane"]
        R["runner.py<br/>Orchestrator"] --> F["faults.py<br/>Inject & Teardown"]
        R --> J[("results.json<br/>Telemetry")]
        R --> RP["reporter.py<br/>AI Post-Mortem"]
        P["probe.py<br/>Health Sensor"]
    end
    subgraph TW["🎯 Target Workload (Docker)"]
        T["target-app<br/>FastAPI + Uvicorn :8000"]
    end
    R -- "HTTP /health" --> T
    F -- "Docker CLI: exec, update, inspect" --> T
    RP -- "Groq API" --> L(("🤖 LLM"))
```

<details>
<summary><b>📂 Click to see what each file does</b></summary>

<br>

| File | Role |
|---|---|
| `app.py` + `Dockerfile` | The **target service**: a FastAPI app in a container named `target-app` running with `--restart always`. Endpoints: `/health` (status, uptime, active delay), `/set-latency` (adds artificial lag), `/stress-mem` (allocates 15 MB on demand) |
| `probe.py` | Health sensor. Polls `/health` with strict timeouts (0.5–1.0 s) and measures round-trip latency in ms |
| `faults.py` | The **fault engine**. Holds the Docker/OS commands that break the target *and* the cleanup commands that restore it |
| `runner.py` | The **CLI entry point**. Runs the whole experiment lifecycle and logs the results |
| `reporter.py` | Reads the latest run from `results.json` and asks Groq's API to write a 3-sentence post-incident report. Falls back gracefully if `GROQ_API_KEY` is missing |

</details>

---

## 💥 The Three Faults

<details>
<summary><b>🧨 1. Crash Fault</b> &nbsp;<code>--fault crash</code></summary>

<br>

**What it does:** runs `docker exec target-app kill -9 1` to kill PID 1 (the Uvicorn server) inside the container.

**Why not `docker kill`?** Running `docker kill` from the host tells Docker *you* stopped the container on purpose, which suppresses the `--restart always` policy. Killing PID 1 from *inside* mimics a real unhandled crash. The container exits with code `137`, Docker sees an unexpected exit, and restarts it.

**Recovery measured by:** polling `/health` every 0.5 s until it returns `HTTP 200`, then recording the elapsed time and checking the container's `RestartCount`.

</details>

<details>
<summary><b>🧠 2. Memory Constraint Fault</b> &nbsp;<code>--fault memory</code></summary>

<br>

**What it does:** runs `docker update --memory 6m --memory-swap 6m target-app` to cap the container's RAM at 6 MB (via Linux cgroups), then hits `/stress-mem` to force a 15 MB allocation.

**What happens:** the Linux OOM killer terminates the process. Python + FastAPI needs roughly 25–30 MB just to boot, so the container falls into a restart loop, similar to Kubernetes `CrashLoopBackOff`, until `teardown_memory_limit()` restores the 512 MB limit.

**Recovery measured by:** how quickly the service boots and passes `/health` once the cap is lifted.

</details>

<details>
<summary><b>🐢 3. Latency Fault</b> &nbsp;<code>--fault latency</code></summary>

<br>

**What it does:** sends `POST /set-latency?delay=0.35`, adding a 350 ms delay to every `/health` response for a 3-second observation window.

**Why app-level and not Linux `tc netem`?** `tc` needs privileged `NET_ADMIN` capabilities, which behave inconsistently on Windows Docker Desktop and macOS Colima. An application hook keeps the tool cross-platform with no privileged flags.

**Recovery measured by:** resetting the delay to `0.0 s` and polling until latency drops below `100 ms`.

</details>

---

## 🚀 Quick Start

### Prerequisites

- Python 3.10+
- Docker (Desktop, Colima, or Engine) up and running
- *(Optional)* a free [Groq API key](https://console.groq.com) for AI summaries

### 1️⃣ Clone and install

```bash
git clone https://github.com/<your-username>/chaosloop.git
cd chaosloop
pip install -r requirements.txt
```

### 2️⃣ Build and start the target app

```bash
docker build -t target-app .
docker run -d --name target-app --restart always -p 8000:8000 target-app
```

Check that it's alive: <http://localhost:8000/health>

### 3️⃣ *(Optional)* Enable AI summaries

```bash
# macOS / Linux
export GROQ_API_KEY="your_key_here"

# Windows (PowerShell)
$env:GROQ_API_KEY="your_key_here"
```

### 4️⃣ Run an experiment

```bash
python runner.py --fault crash --summarize
python runner.py --fault memory --summarize
python runner.py --fault latency --summarize
```

> 💡 Drop `--summarize` if you only want the raw JSON telemetry.

---

## 🔁 How an Experiment Runs

Every `python runner.py --fault <type> --summarize` follows the same six steps:

| # | Step | What happens |
|:-:|---|---|
| 1 | 🩺 **Pre-flight check** | Confirms the container is running and records baseline latency (e.g. `14.1 ms`) and `RestartCount`. Starts the container if it's down |
| 2 | 💣 **Fault injection** | Calls the matching `inject_*()` function in `faults.py` |
| 3 | 📡 **Active polling** | Every 0.5 s (25 s timeout) checks `/health` and `docker inspect` to track state: `running`, `restarting`, or down |
| 4 | 🧹 **Guaranteed teardown** | A `try...finally` block always runs `teardown_*()`, even on `Ctrl+C` or an error |
| 5 | 💾 **Telemetry saved** | Appends a JSON record to `results.json` |
| 6 | 🤖 **AI summary** | With `--summarize`, `reporter.py` sends the record to Groq and prints a 3-sentence post-mortem |

### 📄 What gets logged

Each run in `results.json` stores: timestamp, fault type, baseline latency, recovery time (seconds), restart delta, and final health status.

### 🗒️ Example AI post-mortem

> *"The target service was crashed by killing its main process. It recovered in a few seconds after Docker restarted the container automatically. This meets operational expectations for a single-instance service."*
>
> *(Illustrative output. Real summaries depend on your run data.)*

---

## 🧠 Design Decisions

- **🛡️ Safe cleanup with `finally`:** A chaos tool that leaves your system broken after it crashes is worse than no tool. Teardown is guaranteed no matter how the test ends.
- **📦 Local JSON telemetry:** No Prometheus or Grafana needed. Results stay portable, easy to inspect in CI/CD, and simple to feed into an LLM.
- **🔒 Constrained AI:** The LLM never runs commands or injects faults. It only reads results at the end of the pipeline as a summarizer (`temperature=0.2`), so there's no risk of hallucinated shell commands.
- **🌍 Cross-platform:** Handles Colima sockets on macOS, exit code `137` pipe drops during `docker exec kill -9 1`, and avoids `NET_ADMIN` entirely.

---

## 🛠️ Tech Stack

| Layer | Tools |
|---|---|
| Language | Python |
| Target service | FastAPI, Uvicorn |
| Containers | Docker (`--restart always`, cgroups) |
| LLM | Groq API (`qwen/qwen3.8-27b`) |
| Data | JSON |

---

## 🔮 Future Ideas

- [ ] More faults (disk fill, CPU throttling, dependency outage)
- [ ] Multi-container experiments
- [ ] HTML report with recovery-time charts
- [ ] CI/CD workflow that runs chaos tests on every push

---

## 🤝 Contributing

Ideas and pull requests are welcome! Open an issue to discuss what you'd like to change.

---

<div align="center">

### 👩‍💻 Created by **Pulkita Agrawal**

*Built while learning how real systems fail, and how they recover.* 🌱

⭐ If you found this project useful, consider giving it a star!

</div>