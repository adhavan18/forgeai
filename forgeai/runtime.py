"""the generic runner: loads ANY agent definition the factory produced and answers questions.

loop per question: retrieve -> (abstain gate) -> model plans: call a tool or answer ->
act -> check (citations real? numbers grounded?) -> return a contract-shaped answer + full trace.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Optional

import yaml

from .docs import chunk_documents, load_folder
from .llm import LLM, LLMError
from .retrieval import Index
from .schemas import AgentDefinition, AgentTrace
from .textutil import looks_like_refusal, numbers, sentences
from .tools import REGISTRY, ToolContext

OUTPUT_CONTRACT = {
    "type": "object",
    "required": ["action"],
    "oneOf": [
        {"properties": {"action": {"const": "tool"}, "tool": {"type": "string"}, "args": {"type": "object"}},
         "required": ["action", "tool", "args"]},
        {"properties": {"action": {"const": "answer"}, "answer": {"type": "string"},
                        "citations": {"type": "array", "items": {"type": "string"}},
                        "refused": {"type": "boolean"}},
         "required": ["action", "answer", "citations", "refused"]},
    ],
}

PROTOCOL = """# Output format (strict)
Reply with ONE JSON object and nothing else.
To answer: {"action": "answer", "answer": "<your answer>", "citations": ["<passage id>", ...], "refused": false}
To refuse: {"action": "answer", "answer": "<the refusal message>", "citations": [], "refused": true}
{tool_line}Only cite passage ids that appear in the PASSAGES block. Never invent ids."""

TOOL_LINE = """To call a tool first: {"action": "tool", "tool": "<tool name>", "args": {...}}  (you will get the result back, then answer)
Available tools: {tools}
"""


def load_definition(path: Path) -> AgentDefinition:
    path = Path(path)
    data = yaml.safe_load(path.read_text(encoding="utf-8")) if path.suffix in (".yaml", ".yml") else json.loads(path.read_text(encoding="utf-8"))
    return AgentDefinition.model_validate(data)


def save_definition(defn: AgentDefinition, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(defn.model_dump(mode="json"), sort_keys=False, allow_unicode=True, width=110),
                    encoding="utf-8")


class Agent:
    _index_cache: dict[tuple, Index] = {}

    def __init__(self, defn: AgentDefinition, llm: Optional[LLM] = None, base_dir: Optional[Path] = None,
                 today=None):
        self.defn = defn
        self.llm = llm or LLM("agent")
        kdir = Path(str(defn.knowledge_dir).replace("\\", "/"))   # definitions written on windows still load on linux/mac
        if not kdir.is_absolute() and base_dir is not None:
            kdir = (base_dir / kdir).resolve()
        self.kdir = kdir
        r = defn.retrieval
        key = (str(kdir), r.chunk_size, r.chunk_overlap)
        if key not in Agent._index_cache:
            chunks = chunk_documents(load_folder(kdir), r.chunk_size, r.chunk_overlap)
            Agent._index_cache[key] = Index(chunks, r)
        self.index = Agent._index_cache[key]
        self.index.cfg = r
        self.tool_ctx = ToolContext(kdir, today=today)
        self.tool_names = [t.name for t in defn.tools if t.name in REGISTRY]

    # ------------------------------------------------------------------
    def _messages(self, question: str, hits) -> list[dict]:
        tool_line = ""
        if self.tool_names:
            desc = "; ".join(f"{n}({json.dumps(REGISTRY[n].args_schema)}): {REGISTRY[n].description}" for n in self.tool_names)
            tool_line = TOOL_LINE.replace("{tools}", desc)
        system = self.defn.system_prompt() + "\n\n" + PROTOCOL.replace("{tool_line}", tool_line)
        ctx = "\n\n".join(f"[{c.id}] ({c.doc} > {c.section})\n{c.text}" for c, _ in hits) or "(no passages found)"
        user = f"PASSAGES:\n{ctx}\n\nQUESTION: {question}\n\nAnswer only from the passages{' and tool results' if self.tool_names else ''}. Reply with the JSON object."
        return [{"role": "system", "content": system}, {"role": "user", "content": user}]

    def answer(self, question: str, stage: str = "agent") -> AgentTrace:
        t0 = time.time()
        hits, best = self.index.search(question)
        tr = AgentTrace(question=question, best_similarity=round(best, 4),
                        retrieved=[{"chunk_id": c.id, "doc": c.doc, "section": c.section, "score": round(s, 4),
                                    "text": c.text} for c, s in hits])
        thr = self.defn.retrieval.abstain_threshold
        if thr > 0 and best < thr and "weather" not in self.tool_names:
            tr.answer, tr.refused, tr.abstained_by_gate = self.defn.refusal_message, True, True
            tr.latency_s = round(time.time() - t0, 2)
            return tr

        msgs = self._messages(question, hits)
        valid_ids = {c.id for c, _ in hits}
        out: dict = {}
        for step in range(4):
            tr.steps = step + 1
            try:
                out = self.llm.json(msgs, stage=stage, max_tokens=1200)
            except LLMError as e:
                tr.contract_ok = False
                tr.raw_output = str(e)
                tr.error = str(e)[:300]
                out = {}
                break
            tr.raw_output = json.dumps(out, ensure_ascii=False)
            if out.get("action") == "tool" and step < 3:
                name = out.get("tool")
                if name not in self.tool_names:
                    res = {"error": f"tool {name!r} is not available. available: {self.tool_names}"}
                else:
                    try:
                        res = REGISTRY[name].run(out.get("args") or {}, self.tool_ctx)
                    except Exception as e:  # tools must never crash the agent
                        res = {"error": str(e)}
                tr.tool_calls.append({"tool": name, "args": out.get("args"), "result": res})
                msgs = msgs + [{"role": "assistant", "content": json.dumps(out)},
                               {"role": "user", "content": f"TOOL RESULT ({name}): {json.dumps(res, ensure_ascii=False)[:3000]}\n"
                                                           "Now reply with the final answer JSON (or another tool call if really needed)."}]
                continue
            # check step: an agent that HAS tools and refuses without trying any of them gets exactly one nudge.
            # small models refuse on thin passages before thinking of the catalogue lookup or the calculator.
            if (out.get("action") == "answer" and out.get("refused") and self.tool_names and not tr.tool_calls
                    and step == 0 and not tr.abstained_by_gate):
                tr.refusal_rechecked = True
                msgs = msgs + [{"role": "assistant", "content": json.dumps(out)},
                               {"role": "user", "content": "Before refusing: could one of your tools answer this? "
                                f"({', '.join(self.tool_names)}). If yes, call it now. If no tool or passage can answer it, "
                                "repeat the refusal JSON."}]
                continue
            break

        answer = str(out.get("answer") or "").strip()
        cites = out.get("citations") or []
        if not isinstance(cites, list):
            cites = [str(cites)]
        cites = [str(c).strip("[] ") for c in cites]
        tr.contract_ok = tr.contract_ok and out.get("action") == "answer" and isinstance(out.get("refused"), bool)
        if any(c not in valid_ids for c in cites):
            tr.contract_ok = False
        tr.citations = [c for c in cites if c in valid_ids]
        tr.refused = bool(out.get("refused")) or (not tr.citations and not tr.tool_calls and looks_like_refusal(answer))
        if not answer:
            answer, tr.refused = self.defn.refusal_message, True

        if self.defn.strict_grounding and not tr.refused:
            answer = self._firewall(answer, question, tr)
        tr.answer = answer
        tr.latency_s = round(time.time() - t0, 2)
        return tr

    def _firewall(self, answer: str, question: str, tr: AgentTrace) -> str:
        """drop sentences carrying numbers that appear nowhere in passages, tool results or question.
        cheap, deterministic, and it catches the classic small-model failure: a confident made-up figure."""
        allowed = set()
        for r in tr.retrieved:
            allowed |= numbers(r["text"])
        for t in tr.tool_calls:
            allowed |= numbers(json.dumps(t.get("result")))
        allowed |= numbers(question)
        keep = []
        for s in sentences(answer):
            bad = numbers(s) - allowed - {"1", "2", "3"}   # list markers / ordinals are noise
            if bad:
                tr.firewall_removed.append(s)
            else:
                keep.append(s)
        if not keep:
            tr.refused = True
            return self.defn.refusal_message
        return " ".join(keep)
