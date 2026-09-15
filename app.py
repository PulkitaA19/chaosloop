import time
from fastapi import FastAPI, Query

app = FastAPI()
start_time = time.time()
simulated_delay_seconds = 0.0

@app.get("/health")
def health():
    if simulated_delay_seconds > 0:
        time.sleep(simulated_delay_seconds)
    uptime_seconds = round(time.time() - start_time, 2)
    return {
        "status": "healthy",
        "uptime_seconds": uptime_seconds,
        "delay_applied": simulated_delay_seconds
    }

@app.post("/set-latency")
def set_latency(delay: float = Query(0.0)):
    global simulated_delay_seconds
    simulated_delay_seconds = delay
    return {"message": f"Simulated delay set to {delay}s"}

@app.get("/stress-mem")
def stress_mem():
    # Allocates ~15MB of RAM abruptly; crashes if container memory is capped under 15MB
    data = bytearray(15 * 1024 * 1024)
    return {"allocated_bytes": len(data)}

@app.get("/")
def root():
    return {"message": "Target service running"}