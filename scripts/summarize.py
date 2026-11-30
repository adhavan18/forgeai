"""collects the numbers from every committed run into RESULTS.md (so the readme never drifts from the artifacts)."""
from __future__ import annotations

import json
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
RUNS = ROOT / "runs"


def pct(x):
    return "-" if x is None else f"{x * 100:.0f}%"


def main() -> None:
    L = ["# results\n",
         "every number here is read from the committed run folders by `scripts/summarize.py`. "
         "small eval sets, so look at the intervals before reading anything into a difference.\n"]
    L.append("## factory runs\n")
    L.append("| run | agent tools | gaps flagged | eval cases (dev/holdout) | audit rejected | judge reliability (combined) | "
             "dev baseline -> final | holdout initial -> final (95% ci) | hallucination | refusal acc | stop reason | scored by |")
    L.append("|---|---|---|---|---|---|---|---|---|---|---|---|")
    for run in sorted(p for p in RUNS.iterdir() if (p / "scorecard.json").exists() and not p.name.startswith(("_", "console_"))):
        sc = json.loads((run / "scorecard.json").read_text(encoding="utf-8"))
        audit = json.loads((run / "03_eval_audit.json").read_text(encoding="utf-8"))
        rel = json.loads((run / "04_judge_reliability.json").read_text(encoding="utf-8"))
        req = yaml.safe_load((run / "01_requirements.yaml").read_text(encoding="utf-8"))
        agent = yaml.safe_load((run / "agent.yaml").read_text(encoding="utf-8"))
        dev = sc["dev_iterations"]
        kept = [c for c in dev if "rolled back" not in c["label"]]
        h0, h1 = (sc["holdout"] or {}).get("initial"), (sc["holdout"] or {}).get("final")
        fa = sc["final_all"]
        L.append(f"| `{run.name}` | {', '.join(t['name'] for t in agent['tools']) or 'none'} | {len(req.get('gaps', []))} | "
                 f"{audit['final_total']} ({audit['split']['dev']}/{audit['split']['holdout']}) | {audit['rejected_total']} | "
                 f"{pct(rel['overall'].get('combined'))} | {pct(dev[0]['pass_rate'])} -> {pct(kept[-1]['pass_rate'])} | "
                 f"{pct(h0['pass_rate']) if h0 else '-'} -> {pct(h1['pass_rate']) if h1 else '-'}"
                 f"{f' ({pct(h1['ci95'][0])}-{pct(h1['ci95'][1])})' if h1 else ''} | "
                 f"{pct(fa['hallucination_rate'])} | {pct(fa['refusal_accuracy'])} | {sc['stop_reason']} | "
                 f"`{json.loads((run / 'run_manifest.json').read_text(encoding='utf-8')).get('judge_used_for_scores', '?')}` |")
    L.append("")
    L.append("## judge reliability per run\n")
    for run in sorted(p for p in RUNS.iterdir() if (p / "04_judge_reliability.json").exists() and not p.name.startswith(("_", "console_"))):
        rel = json.loads((run / "04_judge_reliability.json").read_text(encoding="utf-8"))
        acc = rel["accuracy_by_mutant"]
        muts = sorted({m for v in acc.values() for m in v})
        L.append(f"**{run.name}**\n")
        L.append("| judge | " + " | ".join(muts) + " | overall |")
        L.append("|---" * (len(muts) + 2) + "|")
        for j, v in acc.items():
            L.append(f"| {j} | " + " | ".join(pct(v.get(m)) for m in muts) + f" | {pct(rel['overall'][j])} |")
        L.append("")
    for name, title in [("COMPARISON.json", "factory vs hand-written baseline")]:
        for run in sorted(RUNS.iterdir()):
            p = run / name
            if p.exists():
                d = json.loads(p.read_text(encoding="utf-8"))
                L.append(f"## {title} ({run.name})\n")
                L.append(f"factory {pct(d['factory']['pass_rate'])} vs hand-written {pct(d['other']['pass_rate'])} on the same "
                         f"{d['factory']['n']} cases. factory wins {len(d['factory_wins'])}, hand-written wins "
                         f"{len(d['other_wins'])}. details in `{run.name}/COMPARISON.md`.\n")
    for run in sorted(RUNS.iterdir()):
        if (run / "REGRESSION.md").exists():
            first = (run / "REGRESSION.md").read_text(encoding="utf-8").splitlines()
            L.append(f"## regression run ({run.name})\n")
            L += [l for l in first[:8] if l.strip()]
            L.append(f"\nfull list in `{run.name}/REGRESSION.md`.\n")
    review = ROOT / "data" / "results_review.md"     # hand-written read of every remaining failure
    if review.exists():
        L.append(review.read_text(encoding="utf-8"))
    (ROOT / "RESULTS.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print("wrote RESULTS.md")


if __name__ == "__main__":
    main()
