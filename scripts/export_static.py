"""export the console as a static, read-only site (github pages serves it from /docs).

every finished run becomes one json bundle, produced by the same functions the live api uses, so the snapshot
shows exactly what the server would. chat in the snapshot replays answers recorded during the evaluation run.

    python scripts/export_static.py
"""
import json
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs"

import sys  # noqa: E402

sys.path.insert(0, str(ROOT))
from forgeai.server import get_run, list_runs  # noqa: E402


def main() -> None:
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "static").mkdir(parents=True)
    (OUT / "api" / "runs").mkdir(parents=True)
    for f in ("app.css", "app.js"):
        shutil.copy(ROOT / "web" / f, OUT / "static" / f)
    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    html = html.replace('href="/static/', 'href="static/').replace('src="/static/', 'src="static/')
    html = html.replace('<script src="static/app.js">', '<script>window.FORGE_STATIC = true;</script>\n  <script src="static/app.js">')
    (OUT / "index.html").write_text(html, encoding="utf-8")

    runs = [r for r in list_runs() if r["complete"] and not re.match(r"^(_|console_)", r["run"])]
    (OUT / "api" / "runs.json").write_text(json.dumps(runs), encoding="utf-8")
    for r in runs:
        bundle = get_run(r["run"])
        (OUT / "api" / "runs" / f"{r['run']}.json").write_text(json.dumps(bundle, default=str), encoding="utf-8")
        print(f"exported {r['run']}: {(OUT / 'api' / 'runs' / (r['run'] + '.json')).stat().st_size // 1024} kb")
    (OUT / ".nojekyll").write_text("", encoding="utf-8")
    print(f"static site in {OUT} ({len(runs)} runs)")


if __name__ == "__main__":
    main()
