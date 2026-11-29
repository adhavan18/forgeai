"""the tool registry the factory picks from.

each tool declares (a) what capability it serves and (b) a hard precondition. the generator's
llm proposes tools, but a tool only gets attached if the requirements flag its capability AND
the precondition holds. an hr agent can't end up with a weather tool even if the model asks for it.
"""
from __future__ import annotations

import ast
import datetime as dt
import operator
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import httpx

from .docs import load_folder
from .textutil import content_tokens, norm


@dataclass
class ToolSpec:
    name: str
    capability: str
    description: str
    args_schema: dict[str, Any]
    precondition: Callable[[Any, dict], tuple[bool, str]]
    run: Callable[[dict, "ToolContext"], Any]


@dataclass
class ToolContext:
    knowledge_dir: Path
    today: dt.date | None = None

    _tables: dict | None = None

    def tables(self) -> dict[str, Any]:
        if self._tables is None:
            self._tables = {d.name: d for d in load_folder(self.knowledge_dir) if d.kind == "csv"}
        return self._tables


# ------------------------------------------------------------------ csv lookup

def _cmp(cell: str, cond: str) -> bool:
    cond = str(cond).strip()
    m = re.match(r"^(<=|>=|<|>|=|!=)\s*(-?[\d.]+)$", cond)
    if m:
        try:
            x = float(str(cell).replace(",", ""))
        except ValueError:
            return False
        op, v = m.group(1), float(m.group(2))
        return {"<": x < v, ">": x > v, "<=": x <= v, ">=": x >= v, "=": x == v, "!=": x != v}[op]
    a, b = norm(str(cell)), norm(cond)
    return a == b or (len(b) >= 3 and b in a)


def csv_lookup(args: dict, ctx: ToolContext) -> Any:
    tables = ctx.tables()
    if not tables:
        return {"error": "no csv tables in the knowledge folder"}
    fname = args.get("file")
    cands = [tables[fname]] if fname in tables else list(tables.values())
    filters = args.get("filters") or {}
    if not isinstance(filters, dict):
        return {"error": "filters must be an object like {\"column\": \"value\"}"}
    query = str(args.get("query") or "")
    limit = int(args.get("limit") or 5)
    results = []
    for t in cands:
        colmap = {norm(c): c for c in t.columns}
        bad = [k for k in filters if norm(k) not in colmap]
        if bad and len(cands) == 1:
            return {"error": f"unknown column(s) {bad}; columns are {t.columns}"}
        qtok = set(content_tokens(query))
        for r in t.rows:
            if any(norm(k) in colmap and not _cmp(r[colmap[norm(k)]], v) for k, v in filters.items()):
                continue
            score = 1.0
            if qtok:
                rt = set(content_tokens(" ".join(r.values())))
                score = len(qtok & rt) / len(qtok)
                if score < 0.5:
                    continue
            results.append((score, t.name, r))
    results.sort(key=lambda x: -x[0])
    return {"matches": len(results), "rows": [{"_file": f, **r} for _, f, r in results[:limit]]}


# ------------------------------------------------------------------ calculator

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.Pow: operator.pow, ast.Mod: operator.mod, ast.USub: operator.neg, ast.UAdd: operator.pos,
        ast.FloorDiv: operator.floordiv}
_FUNCS = {"round": round, "min": min, "max": max, "abs": abs, "sum": lambda *a: sum(a)}


def _eval(node: ast.AST) -> float:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.left), _eval(node.right))
    if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
        return _OPS[type(node.op)](_eval(node.operand))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS:
        return _FUNCS[node.func.id](*[_eval(a) for a in node.args])
    raise ValueError("only arithmetic is allowed")


def calculator(args: dict, ctx: ToolContext) -> Any:
    expr = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", str(args.get("expression", ""))).replace("^", "**")
    expr = re.sub(r"(?i)\b(?:usd|inr|eur|us\$|\$)\s*", "", expr)
    expr = re.sub(r"(?<=[\d)])\s*[x×]\s*(?=[\d(])", "*", expr)
    expr = re.sub(r"(\d)\s*%", r"(\1/100)", expr)
    try:
        v = _eval(ast.parse(expr, mode="eval").body)
        return {"expression": expr, "result": round(v, 6) if isinstance(v, float) else v}
    except Exception as e:
        return {"error": f"could not evaluate {expr!r}: {e}"}


# ------------------------------------------------------------------ date

def current_date(args: dict, ctx: ToolContext) -> Any:
    today = ctx.today or dt.date.today()
    out: dict[str, Any] = {"today": today.isoformat(), "weekday": today.strftime("%A")}
    if args.get("add_days") not in (None, ""):
        d = today + dt.timedelta(days=int(float(args["add_days"])))
        out["date_after_add_days"] = d.isoformat()
        out["weekday_after_add_days"] = d.strftime("%A")
    if args.get("days_until"):
        try:
            out["days_until"] = (dt.date.fromisoformat(str(args["days_until"])[:10]) - today).days
        except ValueError:
            out["error"] = "days_until must be YYYY-MM-DD"
    return out


# ------------------------------------------------------------------ weather (open-meteo, keyless)

def weather(args: dict, ctx: ToolContext) -> Any:
    loc = str(args.get("location", "")).strip()
    days = max(1, min(7, int(args.get("days") or 3)))
    try:
        g = httpx.get("https://geocoding-api.open-meteo.com/v1/search",
                      params={"name": loc, "count": 1}, timeout=15).json()
        if not g.get("results"):
            return {"error": f"location {loc!r} not found"}
        p = g["results"][0]
        f = httpx.get("https://api.open-meteo.com/v1/forecast", timeout=15, params={
            "latitude": p["latitude"], "longitude": p["longitude"], "forecast_days": days, "timezone": "auto",
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum,wind_speed_10m_max,wind_gusts_10m_max"}).json()
        d = f["daily"]
        return {"location": f"{p['name']}, {p.get('country', '')}", "units": f.get("daily_units"),
                "daily": [dict(zip(d.keys(), vals)) for vals in zip(*d.values())]}
    except Exception as e:
        return {"error": f"weather service failed: {e}"}


# ------------------------------------------------------------------ registry

def _pre_csv(req, inv) -> tuple[bool, str]:
    if not inv.get("has_tabular"):
        return False, "no csv table in the document folder"
    if not req.capabilities.tabular_lookup:
        return False, "requirements do not call for looking up table rows"
    return True, "csv present and requirements need row lookups"


def _pre_flag(flag: str, why: str):
    def f(req, inv):
        return (True, why) if getattr(req.capabilities, flag) else (False, f"requirements do not need {flag.replace('_', ' ')}")
    return f


REGISTRY: dict[str, ToolSpec] = {
    "csv_lookup": ToolSpec(
        "csv_lookup", "tabular_lookup",
        "Exact row lookup in the CSV tables of the knowledge folder (filter by column values, or free-text query).",
        {"file": "optional csv file name", "filters": {"<column>": "value | <=N | >=N"}, "query": "optional free text", "limit": 5},
        _pre_csv, csv_lookup),
    "calculator": ToolSpec(
        "calculator", "arithmetic",
        "Evaluates an arithmetic expression exactly, e.g. totals, quantities times unit price, percentages.",
        {"expression": "e.g. 4 * 1250.50 * (1 - 0.05)"},
        _pre_flag("arithmetic", "requirements involve computing totals / quantities"), calculator),
    "current_date": ToolSpec(
        "current_date", "current_date",
        "Returns today's date; can add days or count days until a date (deadlines, lead times, expiry).",
        {"add_days": "optional int", "days_until": "optional YYYY-MM-DD"},
        _pre_flag("current_date", "requirements involve dates relative to today"), current_date),
    "weather": ToolSpec(
        "weather", "live_weather",
        "Live weather forecast for a named place (open-meteo): temperature, precipitation, wind, gusts.",
        {"location": "city or port name", "days": "1-7"},
        _pre_flag("live_weather", "requirements need live weather forecasts"), weather),
}


def registry_for_prompt() -> list[dict]:
    return [{"name": t.name, "capability": t.capability, "description": t.description} for t in REGISTRY.values()]
