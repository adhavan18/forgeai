"""forgeai console: a small fastapi service over the run folders.

  GET  /api/runs                     list of runs with headline numbers
  GET  /api/runs/{run}               everything a run produced, in one bundle
  POST /api/runs/{run}/chat          ask the produced agent a question, get the answer + full trace
  POST /api/login                    passcode -> short-lived signed token (builds spend api quota)
  POST /api/build                    start a factory run (bearer token), returns a job id
  GET  /api/build/{job}/events       server-sent events: live log lines + stage changes + final status

run with:  uvicorn forgeai.server:app --port 7860
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import threading
import time
import uuid
from collections import defaultdict, deque
from pathlib import Path
from typing import Optional

import yaml
from fastapi import FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .llm import ROOT

RUNS = ROOT / "runs"
WEB = ROOT / "web"
SECRET = os.getenv("FORGE_TOKEN_SECRET") or secrets.token_hex(32)
PASSCODE = os.getenv("FORGE_UI_BUILD_PASSCODE", "")
CHAT_PER_HOUR = int(os.getenv("FORGE_CHAT_PER_HOUR", "60"))
RUN_NAME = re.compile(r"^[a-z0-9_]{1,48}$")

app = FastAPI(title="forgeai console", docs_url="/api/docs", openapi_url="/api/openapi.json")


# ---------------------------------------------------------------- helpers

def _run_dir(run: str) -> Path:
    if not RUN_NAME.match(run):
        raise HTTPException(400, "bad run name")
    d = RUNS / run
    if not (d / "01_requirements.yaml").exists():
        raise HTTPException(404, "no such run")
    return d


def _j(p: Path, default=None):
    if not p.exists():
        return default
    if p.suffix in (".yaml", ".yml"):
        return yaml.safe_load(p.read_text(encoding="utf-8"))
    if p.suffix == ".jsonl":
        return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()]
    return json.loads(p.read_text(encoding="utf-8"))


def _summary(d: Path) -> dict:
    req = _j(d / "01_requirements.yaml", {})
    sc = _j(d / "scorecard.json")
    agent = _j(d / "agent.yaml", {}) or {}
    hold = ((sc or {}).get("holdout") or {}).get("final") if sc else None
    return {
        "run": d.name, "agent_name": req.get("agent_name", d.name), "brief": req.get("brief", ""),
        "complete": sc is not None, "verdict": req.get("groundability_verdict"),
        "tools": [t["name"] for t in agent.get("tools", [])],
        "gaps": len(req.get("gaps", [])),
        "holdout_pass": hold["pass_rate"] if hold else None,
        "all_pass": sc["final_all"]["pass_rate"] if sc else None,
        "n_cases": sc["final_all"]["n"] if sc else None,
        "mtime": d.stat().st_mtime,
    }


# ---------------------------------------------------------------- read api

@app.get("/api/runs")
def list_runs():
    out = [_summary(d) for d in RUNS.iterdir() if d.is_dir() and (d / "01_requirements.yaml").exists()] if RUNS.exists() else []
    return sorted(out, key=lambda r: (not r["complete"], -r["mtime"]))


@app.get("/api/runs/{run}")
def get_run(run: str):
    d = _run_dir(run)
    results = {}
    for f in ("final_dev.jsonl", "final_holdout.jsonl"):
        for row in _j(d / "05_iterations" / f, []) or []:
            results[row["case"]["id"]] = {"trace": row["trace"], "result": row["result"]}
    iters = {}
    for p in sorted((d / "05_iterations").glob("iter*_dev.jsonl")) if (d / "05_iterations").exists() else []:
        iters[p.stem] = {r["case"]["id"]: r["result"]["passed"] for r in _j(p, [])}
    agent = _j(d / "agent.yaml", {})
    system_prompt = None
    if agent:
        from .schemas import AgentDefinition
        system_prompt = AgentDefinition.model_validate(agent).system_prompt()
    return {
        "summary": _summary(d),
        "manifest": _j(d / "run_manifest.json", {}),
        "inventory": _j(d / "00_inventory.json", {}),
        "intake": _j(d / "01_intake_catalogue.json", {}),
        "requirements": _j(d / "01_requirements.yaml", {}),
        "tournament": _j(d / "02_tournament.json", []),
        "evals": _j(d / "03_evals.jsonl", []),
        "audit": _j(d / "03_eval_audit.json", {}),
        "reliability": _j(d / "04_judge_reliability.json", {}),
        "changelog": _j(d / "06_changelog.json", []),
        "scorecard": _j(d / "scorecard.json"),
        "usage": _j(d / "usage.json", {}),
        "agent": agent, "system_prompt": system_prompt,
        "results": results, "iterations": iters,
        "comparison": _j(d / "COMPARISON.json"),
        "report_md": (d / "REPORT.md").read_text(encoding="utf-8") if (d / "REPORT.md").exists() else None,
    }


# ---------------------------------------------------------------- chat

_agents: dict[str, object] = {}
_chat_hits: dict[str, deque] = defaultdict(deque)
_agent_lock = threading.Lock()


class ChatIn(BaseModel):
    question: str


@app.post("/api/runs/{run}/chat")
def chat(run: str, body: ChatIn, request: Request):
    d = _run_dir(run)
    if not (d / "agent.yaml").exists():
        raise HTTPException(409, "this run has no finished agent yet")
    q = body.question.strip()
    if not q or len(q) > 600:
        raise HTTPException(400, "question must be 1-600 characters")
    ip = request.client.host if request.client else "?"
    hits = _chat_hits[ip]
    now = time.time()
    while hits and now - hits[0] > 3600:
        hits.popleft()
    if len(hits) >= CHAT_PER_HOUR:
        raise HTTPException(429, "question limit reached for this hour (the demo runs on a free-tier api key)")
    hits.append(now)
    from .runtime import Agent, load_definition
    with _agent_lock:
        key = f"{run}:{(d / 'agent.yaml').stat().st_mtime}"
        if key not in _agents:
            _agents[key] = Agent(load_definition(d / "agent.yaml"), base_dir=d)
        agent = _agents[key]
    tr = agent.answer(q, stage="console_chat")
    return tr.model_dump()


# ---------------------------------------------------------------- auth (token for builds)

def _sign(payload: dict) -> str:
    raw = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    sig = hmac.new(SECRET.encode(), raw.encode(), hashlib.sha256).hexdigest()
    return f"{raw}.{sig}"


def _verify(token: str) -> dict:
    try:
        raw, sig = token.split(".", 1)
        if not hmac.compare_digest(sig, hmac.new(SECRET.encode(), raw.encode(), hashlib.sha256).hexdigest()):
            raise ValueError
        payload = json.loads(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)))
        if payload["exp"] < time.time():
            raise ValueError
        return payload
    except Exception:
        raise HTTPException(401, "invalid or expired token")


class LoginIn(BaseModel):
    passcode: str


@app.post("/api/login")
def login(body: LoginIn):
    if PASSCODE and not hmac.compare_digest(body.passcode.encode(), PASSCODE.encode()):
        time.sleep(1.0)                      # slow down guessing
        raise HTTPException(401, "wrong passcode")
    return {"token": _sign({"sub": "builder", "exp": time.time() + 3 * 3600}), "expires_in": 3 * 3600,
            "open": not PASSCODE}


def _auth(authorization: Optional[str]) -> None:
    if not PASSCODE:
        return                               # local use: no passcode configured, builds are open
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "missing bearer token")
    _verify(authorization.split(" ", 1)[1])


# ---------------------------------------------------------------- builds + live events

class Job:
    def __init__(self, run: str):
        self.id = uuid.uuid4().hex[:12]
        self.run = run
        self.history: list[dict] = []
        self.status = "running"

    def emit(self, ev: dict) -> None:
        ev["t"] = round(time.time(), 2)
        self.history.append(ev)


JOBS: dict[str, Job] = {}
_build_lock = threading.Lock()
STAGES = [("intake", r"^intake"), ("groundability", r"groundability|requirements:"), ("generator", r"^generator|tools:"),
          ("evals", r"^evalgen"), ("judge", r"judge reliability"), ("tournament", r"^tournament"),
          ("optimizer", r"^optimizer|holdout|eval_it"), ("report", r"^done in")]


@app.post("/api/build")
async def build(brief: str = Form(...), name: str = Form("console"), files: list[UploadFile] = File(...),
                notes: str = Form(""), authorization: Optional[str] = Header(None)):
    _auth(authorization)
    if not brief.strip() or len(brief) > 3000:
        raise HTTPException(400, "brief must be 1-3000 characters")
    if not _build_lock.acquire(blocking=False):
        raise HTTPException(409, "a build is already running; one at a time on the free tier")
    run = "console_" + re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:30]
    try:
        out = RUNS / run
        if out.exists():
            shutil.rmtree(out)
        ddir = out / "_docs"
        ddir.mkdir(parents=True)
        total = 0
        for f in files[:25]:
            data = await f.read()
            total += len(data)
            if total > 30_000_000:
                raise HTTPException(413, "documents too large (30 MB max)")
            (ddir / Path(f.filename or "doc").name).write_bytes(data)
        (out / "_brief.md").write_text(brief, encoding="utf-8")
        if notes.strip():
            (out / "_notes.md").write_text(notes, encoding="utf-8")
    except Exception:
        _build_lock.release()
        raise
    job = Job(run)
    JOBS[job.id] = job

    def work():
        from .factory import run_factory
        cur = [0]                       # index into STAGES; stages only ever move forward

        def log(msg: str):
            m = re.sub(r"^\s+", "", str(msg))
            for i, (s, pat) in enumerate(STAGES):
                if i > cur[0] and re.search(pat, m):
                    cur[0] = i
                    job.emit({"type": "stage", "stage": s})
                    break
            job.emit({"type": "log", "line": m[:400]})
        try:
            job.emit({"type": "stage", "stage": "intake"})
            code = run_factory(out / "_brief.md", ddir, out, answers=(out / "_notes.md") if notes.strip() else None,
                               styles=["strict", "helpful"], judge_audit_cases=3, log=log)
            job.status = "done" if code == 0 else "blocked"
        except Exception as e:  # report the failure instead of dying silently
            job.status = "failed"
            job.emit({"type": "log", "line": f"error: {e}"})
        finally:
            job.emit({"type": "end", "status": job.status, "run": run})
            _build_lock.release()

    threading.Thread(target=work, daemon=True).start()
    return {"job": job.id, "run": run}


@app.get("/api/build/{job_id}/events")
def build_events(job_id: str):
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "no such job")

    def stream():
        # one cursor over the job's history: late subscribers replay everything, nobody sees duplicates
        i, idle = 0, 0.0
        while True:
            while i < len(job.history):
                ev = job.history[i]
                i += 1
                yield f"data: {json.dumps(ev)}\n\n"
                idle = 0.0
                if ev["type"] == "end":
                    return
            time.sleep(0.25)
            idle += 0.25
            if idle >= 15:
                idle = 0.0
                yield ": keep-alive\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ---------------------------------------------------------------- static frontend

@app.get("/api/health")
def health():
    from .llm import available_providers
    return {"ok": True, "providers": available_providers(), "build_gated": bool(PASSCODE)}


if WEB.exists():
    app.mount("/static", StaticFiles(directory=WEB), name="static")


@app.get("/")
def index():
    return FileResponse(WEB / "index.html")


@app.exception_handler(HTTPException)
async def http_error(_, exc: HTTPException):
    return JSONResponse({"error": exc.detail}, status_code=exc.status_code)
