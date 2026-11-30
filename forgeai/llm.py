"""one client for every openai-compatible endpoint (ollama, groq, cerebras, openrouter, gemini).

things a small open model gets wrong that this layer absorbs:
- json wrapped in prose / code fences / <think> blocks -> extracted
- json that doesn't match the schema -> one targeted repair round with the validation error
- rate limits on free tiers -> retry with backoff
every call is cached on disk (so re-running a stage is free and deterministic) and counted
against a per-run token budget.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional, Type, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

ROOT = Path(__file__).resolve().parent.parent

try:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
except Exception:  # pragma: no cover
    pass

PROVIDERS = {
    "ollama": ("http://localhost:11434/v1", None),
    "groq": ("https://api.groq.com/openai/v1", "GROQ_API_KEY"),
    "cerebras": ("https://api.cerebras.ai/v1", "CEREBRAS_API_KEY"),
    "openrouter": ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY"),
    "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "GEMINI_API_KEY"),
}

# preference lists per provider: small open models first. the judge is deliberately taken
# from a different model family than the agent, to blunt self-preference bias.
PREFERRED = {
    # free-tier limits are per model (8k tokens/min, 1k requests/day), so the three roles use three models
    # judge stays on the gpt-oss family because the agent is qwen (different families blunt self-preference)
    "groq": {"agent": ["openai/gpt-oss-20b", "llama-3.1-8b-instant"],
             "builder": ["openai/gpt-oss-120b"],
             "judge": ["openai/gpt-oss-20b", "openai/gpt-oss-120b"],
             "checker": ["openai/gpt-oss-120b"]},
    # cerebras free tier: qwen-3.8-27b gets 450 req/min, gpt-oss-120b only 5 req/min (fine for the ~20 checker calls)
    "cerebras": {"agent": ["qwen-3.8-27b", "llama3.1-8b"],
                 "builder": ["gpt-oss-120b", "qwen-3.8-27b"],
                 "judge": ["gpt-oss-120b"],
                 "checker": ["gpt-oss-120b", "qwen-3.8-27b"]},
    "ollama": {"agent": ["qwen2.5:3b-instruct", "qwen2.5:7b-instruct"], "judge": ["llama3.2:3b", "llama3.1:8b"]},
    "openrouter": {"agent": ["meta-llama/llama-3.1-8b-instruct"], "judge": ["qwen/qwen-2.5-7b-instruct"]},
    "gemini": {"agent": ["gemma-4-26b-a4b-it", "gemma-3-12b-it"], "builder": ["gemma-4-31b-it", "gemma-4-26b-a4b-it"],
               "judge": ["gemma-4-26b-a4b-it", "gemma-4-31b-it"]},
}
# which provider each role tries first: three different model families on purpose.
# builder = openai gpt-oss, agent = alibaba qwen, judge = google gemma (the judge never grades its own family).
ROLE_ORDER = {
    "agent": ["cerebras", "groq", "gemini", "openrouter", "ollama"],
    "builder": ["groq", "cerebras", "gemini", "openrouter", "ollama"],
    "judge": ["gemini", "groq", "cerebras", "openrouter", "ollama"],
    # checker: document-coverage and test-contamination checks. needs exact verbatim quoting more than speed.
    "checker": ["cerebras", "groq", "gemini", "openrouter", "ollama"],
}

T = TypeVar("T", bound=BaseModel)


class BudgetExceeded(RuntimeError):
    pass


class LLMError(RuntimeError):
    pass


class QuotaExhausted(LLMError):
    """a provider's daily quota is gone for this model; the role should fail over to its next model."""


@dataclass
class StageStats:
    calls: int = 0
    cache_hits: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    latency_s: float = 0.0
    json_repairs: int = 0
    json_failures: int = 0
    cached_tokens: int = 0          # what the cache hits originally cost (so cost isn't under-reported)
    cached_latency_s: float = 0.0


@dataclass
class Usage:
    budget_tokens: int = 2_000_000
    stages: dict[str, StageStats] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def stage(self, name: str) -> StageStats:
        with self._lock:
            return self.stages.setdefault(name, StageStats())

    @property
    def spent(self) -> int:
        return sum(s.prompt_tokens + s.completion_tokens for s in self.stages.values())

    def as_dict(self) -> dict[str, Any]:
        out = {k: vars(v).copy() for k, v in self.stages.items()}
        out["_total"] = {
            "tokens": self.spent,
            "budget_tokens": self.budget_tokens,
            "calls": sum(s.calls for s in self.stages.values()),
            "cache_hits": sum(s.cache_hits for s in self.stages.values()),
            "latency_s": round(sum(s.latency_s for s in self.stages.values()), 1),
            "json_repairs": sum(s.json_repairs for s in self.stages.values()),
            "cached_tokens": sum(s.cached_tokens for s in self.stages.values()),
            "total_tokens_incl_cached": self.spent + sum(s.cached_tokens for s in self.stages.values()),
            "total_latency_incl_cached_s": round(sum(s.latency_s + s.cached_latency_s for s in self.stages.values()), 1),
        }
        return out


USAGE = Usage()


def _parse_spec(spec: str) -> tuple[str, str]:
    provider, _, model = spec.partition(":")
    if provider not in PROVIDERS or not model:
        raise ValueError(f"model spec must look like 'provider:model', got {spec!r}")
    return provider, model


def available_providers() -> list[str]:
    out = []
    for name, (_, key) in PROVIDERS.items():
        if key is None:
            try:
                httpx.get("http://localhost:11434/api/tags", timeout=1.5).raise_for_status()
                out.append(name)
            except Exception:
                pass
        elif os.getenv(key):
            out.append(name)
    return out


def _list_models(provider: str) -> list[str]:
    base, key = PROVIDERS[provider]
    headers = {"Authorization": f"Bearer {os.getenv(key)}"} if key else {}
    try:
        r = httpx.get(f"{base}/models", headers=headers, timeout=10)
        r.raise_for_status()
        return [m["id"].removeprefix("models/") for m in r.json().get("data", [])]
    except Exception:
        return []


_CHAINS: dict[str, list[str]] = {}


def resolve_chain(role: str) -> list[str]:
    """ranked list of models for a role, across every configured provider. FORGE_<ROLE>_MODEL (comma list
    allowed) goes first. local ollama is only used when nothing hosted is configured: on a laptop cpu it's
    minutes per answer, fine for offline use, not for a full factory run."""
    if role in _CHAINS:
        return _CHAINS[role]
    chain = [s.strip() for s in os.getenv(f"FORGE_{role.upper()}_MODEL", "").split(",") if s.strip()]
    avail = available_providers()
    hosted = [p for p in ROLE_ORDER.get(role, ROLE_ORDER["agent"]) if p in avail and p != "ollama"]
    for p in hosted or (["ollama"] if "ollama" in avail else []):
        models = _list_models(p)
        pref_role = role if role in PREFERRED[p] else ("agent" if role == "builder" else
                                                       "builder" if role == "checker" and "builder" in PREFERRED[p] else "judge")
        picks = [m for m in PREFERRED[p][pref_role] if not models or m in models][:2]
        chain += [f"{p}:{m}" for m in picks if f"{p}:{m}" not in chain]
    if not chain:
        raise LLMError("no llm provider available: start ollama or put an api key in .env (see README)")
    _CHAINS[role] = chain
    return chain


def resolve_role(role: str) -> str:
    return resolve_chain(role)[0]


# free-tier tokens/minute per model, with a little headroom. FORGE_TPM overrides all of them.
_TPM_BY_PROVIDER = {"groq": 7200, "cerebras": 140000, "gemini": 13500, "openrouter": 30000}
_TPM = int(os.getenv("FORGE_TPM", "0"))
_WINDOW: dict[str, list[list]] = {}
_WLOCK = threading.Lock()


def _throttle(spec: str, tokens: int) -> Optional[list]:
    """sliding-window token limiter per model, so worker threads pace themselves instead of eating 429s.
    returns the window entry so the caller can swap the up-front estimate for the real usage afterwards
    (the estimate assumes the whole max_tokens gets used; real calls use about half, so without the
    correction the limiter wasted ~50% of the quota)."""
    if spec.startswith("ollama:"):
        return None
    limit = _TPM or _TPM_BY_PROVIDER.get(spec.split(":", 1)[0], 7200)
    # monotonic clock on purpose: with time.time() a wall-clock jump backwards (laptop sleep + time sync)
    # turned "wait a few seconds" into "wait for hours" and froze a whole run. waits are also capped.
    while True:
        with _WLOCK:
            now = time.monotonic()
            win = [e for e in _WINDOW.get(spec, []) if 0 <= now - e[0] < 60]
            used = sum(e[1] for e in win)
            if used + tokens <= limit or not win:
                entry = [now, tokens]
                win.append(entry)
                _WINDOW[spec] = win
                return entry
            wait = 60 - (now - win[0][0]) + 0.2
            _WINDOW[spec] = win
        time.sleep(min(61.0, max(0.2, wait)))


class Cache:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.execute("create table if not exists c (k text primary key, v text)")
        self.lock = threading.Lock()

    def get(self, k: str) -> Optional[dict]:
        with self.lock:
            row = self.db.execute("select v from c where k=?", (k,)).fetchone()
        return json.loads(row[0]) if row else None

    def put(self, k: str, v: dict) -> None:
        with self.lock:
            self.db.execute("insert or replace into c values (?,?)", (k, json.dumps(v)))
            self.db.commit()


CACHE = Cache(Path(os.getenv("FORGE_CACHE", ROOT / ".cache" / "llm.sqlite")))
_THINK = re.compile(r"<think>.*?(?:</think>|$)", re.S)     # also an unclosed block cut off by the token limit
# gpt-oss likes non-breaking hyphens and narrow spaces; they break grep, yaml diffs and some terminals
_UNI = str.maketrans({"‐": "-", "‑": "-", "‒": "-", "–": "-", "—": "-", " ": " ",
                      " ": " ", " ": " ", "‘": "'", "’": "'", "“": '"', "”": '"'})


class LLM:
    """a model bound to a role (builder / agent / judge)."""

    def __init__(self, role: str, spec: Optional[str] = None):
        self.role = role
        self.chain = [spec] if spec else list(resolve_chain(role))
        self._lock = threading.Lock()
        self.client = httpx.Client(timeout=httpx.Timeout(300.0, connect=10.0))
        self.failovers: list[str] = []
        self._bind(self.chain[0])

    def _bind(self, spec: str) -> None:
        self.spec = spec
        self.provider, self.model = _parse_spec(spec)
        base, key = PROVIDERS[self.provider]
        self.base = base
        self.headers = {"Authorization": f"Bearer {os.getenv(key)}"} if key else {}

    def _fail_over(self, failed: str, why: str) -> bool:
        """move this role to the next model in its chain. returns False when the chain is used up."""
        with self._lock:
            if self.spec != failed:          # another worker thread already moved on
                return True
            i = self.chain.index(failed) if failed in self.chain else len(self.chain)
            if i + 1 >= len(self.chain):
                return False
            self._bind(self.chain[i + 1])
            self.failovers.append(f"{failed} -> {self.spec} ({why[:80]})")
            print(f"[llm] {self.role}: {failed} exhausted, failing over to {self.spec}", flush=True)
            return True

    def __repr__(self) -> str:
        return f"LLM({self.role}={self.spec})"

    # -------------------------------------------------------------- raw chat
    def chat(self, messages: list[dict], *, stage: str, temperature: float = 0.0,
             json_mode: bool = False, max_tokens: int = 1200, seed: int = 7) -> str:
        st = USAGE.stage(stage)
        parts: list[Any] = [self.spec, messages, temperature, json_mode, max_tokens, seed]
        if self.provider == "cerebras" and "qwen" in self.model:
            parts.append("reasoning=none")     # answers made under the old reasoning behaviour are never reused
        key_src = json.dumps(parts, sort_keys=True)
        key = hashlib.sha256(key_src.encode()).hexdigest()
        hit = CACHE.get(key)
        if hit is not None and hit.get("text"):
            with USAGE._lock:
                st.calls += 1
                st.cache_hits += 1
                # entries cached before cost tracking existed: estimate at ~4 chars per token
                st.cached_tokens += int(hit["tokens"]) if "tokens" in hit else (
                    sum(len(m["content"]) for m in messages) + len(hit["text"])) // 4
                st.cached_latency_s += float(hit.get("latency", 0.0))
            return hit["text"]
        if USAGE.spent > USAGE.budget_tokens:
            raise BudgetExceeded(f"token budget {USAGE.budget_tokens} spent ({USAGE.spent})")

        body: dict[str, Any] = {"model": self.model, "messages": messages, "temperature": temperature,
                                "max_tokens": max_tokens}
        if self.provider in ("ollama", "openrouter", "groq", "cerebras"):
            body["seed"] = seed
        if self.provider == "cerebras":
            body["max_completion_tokens"] = body.pop("max_tokens")
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        if self.provider in ("groq", "cerebras") and "gpt-oss" in self.model:
            body["reasoning_effort"] = "low"
        elif self.provider == "cerebras" and "qwen" in self.model:
            # qwen on cerebras ignores "/no_think" and reasons in a separate field; on long prompts it spent the
            # whole token budget there and returned an empty answer. this is the switch that actually works.
            body["reasoning_effort"] = "none"
        elif self.provider == "groq" and "qwen3" in self.model:
            body["reasoning_effort"] = "none"       # judge: no hidden chain of thought, just the verdict
        t0 = time.time()
        spec_used = self.spec
        try:
            data = self._post(body)
        except QuotaExhausted as e:
            if self._fail_over(spec_used, str(e)):
                return self.chat(messages, stage=stage, temperature=temperature, json_mode=json_mode,
                                 max_tokens=max_tokens, seed=seed)
            raise
        dt = time.time() - t0
        text = (data["choices"][0]["message"].get("content") or "")
        if not text.strip():
            self.last_empty = (f"{self.spec} returned no content (finish_reason="
                               f"{data['choices'][0].get('finish_reason')}, usage={data.get('usage', {}).get('completion_tokens')}, "
                               f"reasoning chars={len(str(data['choices'][0]['message'].get('reasoning') or ''))})")
        text = _THINK.sub("", text).strip().translate(_UNI)
        u = data.get("usage") or {}
        pt = u.get("prompt_tokens") or sum(len(m["content"]) for m in messages) // 4
        ct = u.get("completion_tokens") or len(text) // 4
        with USAGE._lock:
            st.calls += 1
            st.prompt_tokens += pt
            st.completion_tokens += ct
            st.latency_s += dt
        if text:
            # an empty answer is a failure, not a result: caching it once replayed the same failure on every retry
            CACHE.put(key, {"text": text, "tokens": pt + ct, "latency": round(dt, 2)})
        return text

    def _post(self, body: dict) -> dict:
        est = sum(len(m["content"]) for m in body["messages"]) // 4 + min(int(body.get("max_tokens", 800)), 1000)
        entry = _throttle(self.spec, est)
        data = self._post_raw(body)
        if entry is not None:
            u = data.get("usage") or {}
            real = int(u.get("total_tokens") or 0)
            if real:
                with _WLOCK:
                    entry[1] = real
        return data

    def _post_raw(self, body: dict) -> dict:
        delay = 2.0
        last = None
        deadline = time.time() + 900          # rate limits are temporary: keep trying for up to 15 minutes
        for attempt in range(60):
            if time.time() > deadline:
                break
            try:
                r = self.client.post(f"{self.base}/chat/completions", json=body, headers=self.headers)
            except httpx.HTTPError as e:
                last = str(e)
                time.sleep(delay)
                delay = min(delay * 2, 60)
                continue
            if r.status_code == 200:
                return r.json()
            last = f"{r.status_code} {r.text[:300]}"
            if r.status_code == 400 and "reasoning" in r.text.lower() and "reasoning_effort" in body:
                body = {k: v for k, v in body.items() if k != "reasoning_effort"}
                continue
            if r.status_code == 400 and "json_validate_failed" in r.text:
                # groq rejects malformed json server-side; hand the failed text back so the repair loop can fix it
                try:
                    failed = r.json()["error"].get("failed_generation", "")
                except Exception:
                    failed = ""
                return {"choices": [{"message": {"content": failed or "{}"}}], "usage": {}}
            if r.status_code == 400 and "response_format" in body and "json" in r.text.lower():
                body = {k: v for k, v in body.items() if k != "response_format"}
                continue
            if r.status_code in (429, 500, 502, 503, 504):
                ra = r.headers.get("retry-after")
                wait = float(ra) if ra and ra.replace(".", "").isdigit() else delay
                m = re.search(r"try again in (?:(\d+)m)?([\d.]+)s", r.text)
                if m:
                    wait = max(wait, int(m.group(1) or 0) * 60 + float(m.group(2)))
                low = r.text.lower()
                if any(s in low for s in ("tokens per day", "requests per day", "perday", "per day", "daily")):
                    raise QuotaExhausted(f"{self.spec}: daily quota exhausted: {r.text[:200]}")
                if "per hour" in low or "hourly" in low:
                    deadline = max(deadline, time.time() + 3900)   # an hourly cap refills: wait, don't switch models
                    wait = max(wait, 60)
                time.sleep(min(wait + 1.0, 120))
                delay = min(delay * 1.5, 30)
                continue
            break
        raise LLMError(f"{self.spec}: {last}")

    # -------------------------------------------------------------- structured output
    def json(self, messages: list[dict], *, stage: str, schema: Optional[Type[T]] = None,
             temperature: float = 0.0, max_tokens: int = 1500, seed: int = 7) -> Any:
        """returns a dict (or a validated pydantic object if schema is given)."""
        st = USAGE.stage(stage)
        msgs = list(messages)
        err = ""
        for attempt in range(3):
            # a long json cut off by the token limit can't be repaired in the same budget: give retries more room
            text = self.chat(msgs, stage=stage, temperature=temperature if attempt == 0 else 0.0,
                             json_mode=True, max_tokens=int(max_tokens * (1.5 ** attempt)), seed=seed + attempt)
            try:
                obj = extract_json(text)
                # every prompt asks for an object; some models answer with a list (seen with gemma)
                if isinstance(obj, list) and len(obj) == 1 and isinstance(obj[0], dict):
                    obj = obj[0]
                if not isinstance(obj, dict):
                    raise ValueError(f"expected a JSON object, got {type(obj).__name__}")
                return schema.model_validate(obj) if schema else obj
            except (ValueError, ValidationError) as e:
                detail = ""
                try:
                    json.loads(text[text.find("{"):] if "{" in text else text, strict=False)
                except json.JSONDecodeError as je:   # tell the model exactly where its json broke
                    detail = f" (json error: {je.msg} at char {je.pos}, near {text[max(0, je.pos - 60):je.pos + 20]!r})"
                err = f"{str(e)[:600]}{detail} | model said: {text[:200]!r}" + (
                    f" | {getattr(self, 'last_empty', '')}" if not text.strip() else "")
                with USAGE._lock:
                    st.json_repairs += 1
                msgs = list(messages) + [
                    {"role": "assistant", "content": text[:4000]},
                    {"role": "user", "content": f"That output was not valid. Error:\n{err}\n"
                                                "Return ONLY the corrected JSON object, nothing else."},
                ]
        with USAGE._lock:
            st.json_failures += 1
        raise LLMError(f"[{stage}] could not get valid JSON after repairs: {err}")


def _escape_inner_quotes(s: str) -> str:
    """models write prose like (e.g., "do x") inside a json string without escaping the quotes. walk the text and
    treat a quote inside a string as closing it only when the next non-space character is structural."""
    out, in_str, esc = [], False, False
    for i, ch in enumerate(s):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                nxt = next((c for c in s[i + 1:] if not c.isspace()), "")
                if nxt in ",:}]" or nxt == "":
                    in_str = False
                else:
                    out.append('\\"')
                    continue
        elif ch == '"':
            in_str = True
        out.append(ch)
    return "".join(out)


def extract_json(text: str) -> Any:
    try:
        return _extract_json(text)
    except ValueError:
        start = text.find("{")
        if start == -1:
            raise
        return _extract_json(_escape_inner_quotes(text[start:]))


def _extract_json(text: str) -> Any:
    text = _THINK.sub("", text).strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1).strip()
    try:
        # strict=False: models put literal newlines inside strings (bullet lists), which strict json rejects
        return json.loads(text, strict=False)
    except json.JSONDecodeError:
        pass
    # first balanced {...} or [...]
    for open_c, close_c in (("{", "}"), ("[", "]")):
        start = text.find(open_c)
        while start != -1:
            depth, in_str, esc = 0, False, False
            for i in range(start, len(text)):
                ch = text[i]
                if in_str:
                    if esc:
                        esc = False
                    elif ch == "\\":
                        esc = True
                    elif ch == '"':
                        in_str = False
                    continue
                if ch == '"':
                    in_str = True
                elif ch == open_c:
                    depth += 1
                elif ch == close_c:
                    depth -= 1
                    if depth == 0:
                        try:
                            return json.loads(text[start:i + 1], strict=False)
                        except json.JSONDecodeError:
                            break
            start = text.find(open_c, start + 1)
    raise ValueError("no JSON object found in model output")


def load_prompt(_prompt_file: str, **kw: Any) -> str:
    """prompts live in /prompts as files so they're versioned and reviewable."""
    text = (ROOT / "prompts" / f"{_prompt_file}.md").read_text(encoding="utf-8")
    for k, v in kw.items():
        text = text.replace("{{" + k + "}}", v if isinstance(v, str) else json.dumps(v, indent=1, ensure_ascii=False))
    return text
