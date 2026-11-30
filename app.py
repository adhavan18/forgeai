"""streamlit ui: browse factory runs, chat with any produced agent, or build a new one."""
from __future__ import annotations

import hmac
import json
import os
import shutil
import tempfile
from pathlib import Path

import streamlit as st

ROOT = Path(__file__).resolve().parent
RUNS = ROOT / "runs"

# on streamlit cloud the api keys live in st.secrets, never in the repo. a malformed secrets box (values must be
# "quoted") raises here; remember the error type so the page can say what's wrong instead of failing later.
SECRETS_ERROR = None


def _load_secrets(d):
    for k, v in d.items():
        if isinstance(v, str):
            os.environ.setdefault(k, v)
        elif hasattr(v, "items"):          # keys pasted under a [section] still count
            _load_secrets(v)


try:
    _load_secrets(st.secrets)
except FileNotFoundError:
    pass                                   # running locally without a secrets file: .env is used instead
except Exception as e:                     # noqa: BLE001
    SECRETS_ERROR = type(e).__name__

CHAT_LIMIT = int(os.getenv("FORGE_UI_CHAT_LIMIT", "40"))   # per browser session, protects the free-tier quota

st.set_page_config(page_title="ForgeAI", page_icon="⚒️", layout="wide")
st.title("ForgeAI")
st.caption("one paragraph + a folder of documents -> a tested, cited, honest agent")

FIRST = ["procurement_assistant", "sms_assistant", "rehearsal_hr_shore", "rehearsal_weather_passage"]
# the two demos first, then rehearsals, then anything built here (a fresh clone gives every file the same mtime)
runs = sorted([p for p in RUNS.glob("*") if (p / "agent.yaml").exists() and not p.name.startswith(("_", "console_"))],
              key=lambda p: (FIRST.index(p.name) if p.name in FIRST else len(FIRST), -p.stat().st_mtime))
tab_chat, tab_report, tab_build = st.tabs(["Chat with an agent", "Run report", "Build a new agent"])

with tab_chat:
    if not runs:
        st.info("no runs yet. build one in the third tab or with `python -m forgeai build ...`")
    else:
        run = st.selectbox("agent", runs, format_func=lambda p: p.name, key="chat_run")
        from forgeai.llm import LLMError, available_providers
        from forgeai.runtime import Agent, load_definition

        @st.cache_resource(show_spinner="loading agent and index")
        def get_agent(path: str):
            d = load_definition(Path(path) / "agent.yaml")
            return Agent(d, base_dir=Path(path))

        agent = None
        try:
            agent = get_agent(str(run))
        except LLMError:
            st.warning("the live agent needs a model api key, and this deployment can't see one"
                       + (f" (the secrets box didn't parse: {SECRETS_ERROR}; every value needs \"double quotes\")"
                          if SECRETS_ERROR else "") +
                       ". the reports in the next tab still work, and the read-only console with recorded answers is at "
                       "https://adhavan18.github.io/forgeai/")
            st.caption(f"providers visible: {', '.join(available_providers()) or 'none'}")
        if agent is not None:
            d = agent.defn
            st.markdown(f"**{d.name}** v{d.version}: {d.description}  \n"
                        f"tools: `{[t.name for t in d.tools] or 'none'}` | rejected: `{list(d.rejected_tools) or 'none'}` | "
                        f"model: `{agent.llm.spec}`")
            hist = st.session_state.setdefault(f"hist_{run.name}", [])
            for role, content, meta in hist:
                with st.chat_message(role):
                    st.markdown(content)
                    if meta:
                        with st.expander("trace"):
                            st.json(meta)
            used = st.session_state.setdefault("questions_used", 0)
            if used >= CHAT_LIMIT:
                st.warning("question limit for this session reached (this demo runs on a free-tier api key).")
            elif q := st.chat_input("ask the agent"):
                st.session_state["questions_used"] = used + 1
                hist.append(("user", q, None))
                with st.chat_message("user"):
                    st.markdown(q)
                with st.chat_message("assistant"):
                    with st.spinner("retrieving, thinking, checking"):
                        tr = agent.answer(q, stage="ui_chat")
                    body = ("🛑 " if tr.refused else "") + tr.answer
                    if tr.citations:
                        body += "\n\n" + " ".join(f"`{c}`" for c in tr.citations)
                    st.markdown(body)
                    meta = {"refused": tr.refused, "abstained_by_gate": tr.abstained_by_gate, "best_similarity": tr.best_similarity,
                            "tool_calls": tr.tool_calls, "firewall_removed": tr.firewall_removed,
                            "retrieved": [{k: r[k] for k in ("chunk_id", "doc", "score")} for r in tr.retrieved]}
                    with st.expander("trace"):
                        st.json(meta)
                hist.append(("assistant", body, meta))

with tab_report:
    if runs:
        run = st.selectbox("run", runs, format_func=lambda p: p.name, key="report_run")
        sc = json.loads((run / "scorecard.json").read_text(encoding="utf-8"))
        cols = st.columns(4)
        fa, hold = sc["final_all"], (sc["holdout"] or {}).get("final")
        cols[0].metric("held-out pass", f"{hold['pass_rate']:.0%}" if hold else "-",
                       help=f"95% CI {hold['ci95']}" if hold else None)
        cols[1].metric("all cases", f"{fa['pass_rate']:.0%}", f"{fa['passed']}/{fa['n']}")
        cols[2].metric("hallucination rate", f"{fa['hallucination_rate']:.0%}")
        cols[3].metric("refusal accuracy", f"{fa['refusal_accuracy']:.0%}")
        st.line_chart({"dev pass rate": [c["pass_rate"] for c in sc["dev_iterations"]]})
        st.markdown((run / "REPORT.md").read_text(encoding="utf-8"))

with tab_build:
    st.write("runs the full factory unattended (intake questions get default answers, recorded as assumptions).")
    brief = st.text_area("brief", height=120, placeholder="I need an assistant that answers HR policy questions for shore staff...")
    files = st.file_uploader("documents", accept_multiple_files=True, type=["pdf", "md", "txt", "csv", "docx"])
    name = "ui_run_" + "".join(ch for ch in st.text_input("run name", value="demo").lower() if ch.isalnum())[:20]
    need = os.getenv("FORGE_UI_BUILD_PASSCODE", "")
    code_ok = True
    if need:
        given = st.text_input("build passcode", type="password", help="building spends api quota, so it's gated on the hosted app")
        code_ok = hmac.compare_digest(given.encode(), need.encode())
    if st.button("build agent", type="primary", disabled=not (brief and files and code_ok)):
        from forgeai.factory import run_factory
        work = Path(tempfile.mkdtemp())
        ddir = RUNS / name / "_docs"
        if ddir.exists():
            shutil.rmtree(ddir)
        ddir.mkdir(parents=True)
        for f in files[:20]:
            if f.size > 5_000_000:
                st.error(f"{f.name} is over 5 MB, skipped")
                continue
            (ddir / Path(f.name).name).write_bytes(f.getvalue())   # Path().name strips any directory parts
        (work / "brief.md").write_text(brief, encoding="utf-8")
        logbox = st.empty()
        lines: list[str] = []

        def log(m: str):
            lines.append(m)
            logbox.code("\n".join(lines[-25:]))

        with st.status("factory running (this takes a few minutes)", expanded=True):
            code = run_factory(work / "brief.md", ddir, RUNS / name, styles=["strict", "helpful"], log=log)
        st.success("done" if code == 0 else "blocked by the groundability guard; see the report")
        st.markdown((RUNS / name / "REPORT.md").read_text(encoding="utf-8"))
