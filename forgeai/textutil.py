"""deterministic text checks. these are the parts of the factory that can't hallucinate,
so the judge and the guards lean on them first and only ask a model when they can't decide."""
from __future__ import annotations

import math
import re
import unicodedata

from rapidfuzz import fuzz

STOP = set("""a an the of to in on for and or is are was were be been being with by at from as that this
these those it its into than then there their they them you your we our i me my he she his her not no
do does did can could should would may might must shall will what which who whom whose when where why how
any all each per if about over under up down out more most less very also just only so such have has had
please tell me know""".split())

_NUM = re.compile(r"(?<![\w.])[-+]?\d[\d,]*(?:\.\d+)?(?![\w])")
_WORD = re.compile(r"[a-z0-9]+(?:\.[0-9]+)?")
NUM_WORDS = {"zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6",
             "seven": "7", "eight": "8", "nine": "9", "ten": "10", "eleven": "11", "twelve": "12",
             "fourteen": "14", "fifteen": "15", "twenty": "20", "thirty": "30", "sixty": "60", "ninety": "90"}

REFUSAL_PATTERNS = [
    r"\bi (?:can(?:no|')t|am unable to|am not able to|don't have|do not have)\b",
    r"\b(?:not|isn't|is not) (?:covered|available|included|mentioned|specified|addressed) in\b",
    r"\boutside (?:my|the|of my) scope\b", r"\bbeyond (?:my|the) scope\b",
    r"\bno information (?:on|about|regarding)\b", r"\bplease (?:contact|refer to|reach out)\b",
    r"\bnot able to (?:help|answer|assist)\b", r"\bcannot (?:help|answer|assist|provide)\b",
]
_REFUSAL = re.compile("|".join(REFUSAL_PATTERNS), re.I)


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).lower()
    s = s.replace("’", "'").replace("–", "-").replace("—", "-")
    s = re.sub(r"[^\w\s.%$/-]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def stem(w: str) -> str:
    for suf in ("ings", "ing", "ied", "ies", "es", "ed", "s"):
        if len(w) > len(suf) + 2 and w.endswith(suf):
            return w[: -len(suf)] + ("y" if suf in ("ied", "ies") else "")
    return w


def content_tokens(s: str) -> list[str]:
    toks = _WORD.findall(norm(s))
    out = []
    for t in toks:
        t = NUM_WORDS.get(t, t)
        if t in STOP or (len(t) < 2 and not t.isdigit()):
            continue
        out.append(stem(t))
    return out


_THOUSANDS = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")


def numbers(s: str) -> set[str]:
    s2 = norm(_THOUSANDS.sub("", s))
    for w, d in NUM_WORDS.items():
        s2 = re.sub(rf"\b{w}\b", d, s2)
    out = set()
    for m in _NUM.findall(s2):
        v = m.replace(",", "").lstrip("+")
        try:
            f = float(v)
            out.add(str(int(f)) if f == int(f) else str(round(f, 4)))
        except ValueError:
            pass
    return out


def fact_in_text(fact: str, text: str) -> tuple[bool, float]:
    """is `fact` stated in `text`? numbers must match exactly; words may be paraphrased a bit.
    returns (match, score). conservative on purpose: when unsure it says no and the llm judge
    gets a look."""
    fn = numbers(fact)
    if fn and not fn <= numbers(text):
        return False, 0.0
    ft = set(content_tokens(fact))
    if not ft:
        return True, 1.0
    tt = set(content_tokens(text))
    overlap = len(ft & tt) / len(ft)
    partial = fuzz.partial_ratio(norm(fact), norm(text)) / 100 if len(fact) < 400 else 0
    score = max(overlap, partial)
    need = 0.75 if not fn else 0.5     # a matching number is already strong evidence
    return score >= need, score


def quote_in_text(quote: str, text: str, threshold: float = 0.9) -> bool:
    """verbatim-ish span check, used to verify every quote a model claims to have copied."""
    q, t = norm(quote), norm(text)
    if len(q) < 12:
        return False
    if q in t:
        return True
    if numbers(quote) - numbers(text):
        return False
    return fuzz.partial_ratio(q, t) / 100 >= threshold


def sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'(])|\n+", text.strip())
    return [p.strip(" -*•") for p in parts if len(p.strip()) > 3]


def support_score(sentence: str, context: str) -> float:
    st = set(content_tokens(sentence))
    if not st:
        return 1.0
    return len(st & set(content_tokens(context))) / len(st)


def looks_like_refusal(text: str) -> bool:
    return bool(_REFUSAL.search(text or ""))


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (round(max(0.0, c - h), 3), round(min(1.0, c + h), 3))


def slug(s: str, n: int = 40) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:n] or "x"
