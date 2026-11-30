"""drive a build through the console api (the same path the web ui uses) and stream its live events.

    python scripts/console_build.py --brief data/rehearsal/hr_shore/brief.md --docs data/rehearsal/hr_shore/docs --name hr_shore
"""
import argparse
import json
import sys
from pathlib import Path

import httpx

ap = argparse.ArgumentParser()
ap.add_argument("--brief", required=True)
ap.add_argument("--docs", required=True)
ap.add_argument("--name", required=True)
ap.add_argument("--notes", default="")
ap.add_argument("--url", default="http://localhost:7860")
ap.add_argument("--passcode", default="")
a = ap.parse_args()

c = httpx.Client(base_url=a.url, timeout=httpx.Timeout(60, read=None))
tok = c.post("/api/login", json={"passcode": a.passcode}).raise_for_status().json()["token"]
files = [("files", (p.name, p.read_bytes())) for p in sorted(Path(a.docs).iterdir()) if p.is_file()]
job = c.post("/api/build", headers={"Authorization": f"Bearer {tok}"}, files=files,
             data={"brief": Path(a.brief).read_text(encoding="utf-8"), "name": a.name, "notes": a.notes})
if job.status_code != 200:
    sys.exit(f"build refused: {job.status_code} {job.text}")
job = job.json()
print(f"job {job['job']} -> runs/{job['run']}", flush=True)
with c.stream("GET", f"/api/build/{job['job']}/events") as r:
    for line in r.iter_lines():
        if not line.startswith("data: "):
            continue
        ev = json.loads(line[6:])
        if ev["type"] == "stage":
            print(f"== stage: {ev['stage']}", flush=True)
        elif ev["type"] == "log":
            print(f"   {ev['line']}", flush=True)
        elif ev["type"] == "end":
            print(f"== end: {ev['status']} ({ev['run']})", flush=True)
            sys.exit(0 if ev["status"] in ("done", "blocked") else 1)
