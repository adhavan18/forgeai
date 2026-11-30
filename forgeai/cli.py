"""forge: command line entry point."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.panel import Panel

app = typer.Typer(add_completion=False, help="ForgeAI: brief + documents -> tested agent, with evidence.")
console = Console()


def _log(msg: str) -> None:
    console.print(f"[dim]{dt.datetime.now():%H:%M:%S}[/] {msg}")


@app.command()
def build(brief: Path = typer.Option(..., help="text/markdown file with the one-paragraph brief"),
          docs: Path = typer.Option(..., help="folder of documents (pdf, md, txt, docx, csv)"),
          out: Path = typer.Option(..., help="run folder to write all artifacts to"),
          answers: Optional[Path] = typer.Option(None, help="yaml answers to the intake questions (unattended mode)"),
          interactive: bool = typer.Option(False, help="ask the intake questions on the terminal"),
          checkpoint: bool = typer.Option(False, help="pause for human approval/edit of the requirements"),
          styles: str = typer.Option("strict,helpful,checklist", help="prompt styles for the tournament (comma list)"),
          max_iter: int = typer.Option(3, help="critic-optimizer iterations (max 3)"),
          budget: int = typer.Option(2_000_000, help="token budget for the whole run"),
          force: bool = typer.Option(False, help="build even if the groundability guard blocks"),
          judge_audit_cases: int = typer.Option(5, help="cases used to mutation-test the judge")):
    """run the factory end to end."""
    from .factory import run_factory
    code = run_factory(brief, docs, out, answers=answers, interactive=interactive, checkpoint=checkpoint,
                       styles=[s.strip() for s in styles.split(",") if s.strip()], max_iter=min(3, max_iter),
                       budget=budget, force=force, judge_audit_cases=judge_audit_cases, log=_log)
    raise typer.Exit(code)


@app.command()
def chat(definition: Path = typer.Argument(..., help="agent.yaml produced by the factory"),
         trace: bool = typer.Option(False, help="show retrieval + tool trace"),
         ask: Optional[str] = typer.Option(None, help="ask one question and exit")):
    """generic chat runner: loads ANY produced agent definition."""
    from .runtime import Agent, load_definition
    defn = load_definition(definition)
    agent = Agent(defn, base_dir=definition.parent)
    console.print(Panel(f"[bold]{defn.name}[/] v{defn.version}\n{defn.description}\n"
                        f"tools: {[t.name for t in defn.tools] or 'none'} | model: {agent.llm.spec}", title="forgeai chat"))
    while True:
        q = ask or console.input("[bold cyan]you>[/] ").strip()
        if not q or q in ("exit", "quit"):
            break
        tr = agent.answer(q, stage="chat")
        style = "yellow" if tr.refused else "green"
        console.print(Panel(tr.answer, title="refused" if tr.refused else "answer", border_style=style))
        if tr.citations:
            console.print("[dim]sources: " + ", ".join(tr.citations) + "[/]")
        if trace:
            for t in tr.tool_calls:
                console.print(f"[magenta]tool {t['tool']}({json.dumps(t['args'])}) -> {json.dumps(t['result'])[:300]}[/]")
            console.print(f"[dim]best similarity {tr.best_similarity}; retrieved {[r['chunk_id'] for r in tr.retrieved]}"
                          + (f"; firewall removed {tr.firewall_removed}" if tr.firewall_removed else "") + "[/]")
        if ask:
            break


@app.command()
def regress(old_run: Path = typer.Option(...), docs: Path = typer.Option(..., help="the changed document folder"),
            out: Path = typer.Option(...)):
    """documents changed: rebuild from the approved requirements and re-run the old eval set."""
    from .factory import run_regression
    raise typer.Exit(run_regression(old_run, docs, out, log=_log))


@app.command()
def compare(run: Path = typer.Option(..., help="a factory run folder"),
            agent: Path = typer.Option(..., help="another agent definition, e.g. hand-written"),
            out: Optional[Path] = typer.Option(None, help="markdown output (default: <run>/COMPARISON.md)")):
    """factory vs another agent definition on the same eval set."""
    from .factory import run_compare
    raise typer.Exit(run_compare(run, agent, out or run / "COMPARISON.md", log=_log))


@app.command()
def models():
    """show which model each role resolves to."""
    from .llm import LLM, available_providers
    console.print(f"providers available: {available_providers()}")
    for r in ("builder", "agent", "judge", "checker"):
        console.print(f"{r}: {LLM(r).spec}")


if __name__ == "__main__":
    app()
