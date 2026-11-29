# reproduces every committed artifact: demo data, both demo runs, the human baseline comparison,
# the regression run, and the two rehearsal briefs. needs a key in .env (or ollama running).
$ErrorActionPreference = "Stop"
$py = ".\.venv\Scripts\python.exe"
$env:PYTHONIOENCODING = "utf-8"

& $py scripts\build_demo_data.py
& $py -m pytest -q tests

foreach ($d in "sms_assistant", "procurement_assistant") {
    & $py -m forgeai build --brief "data/demos/$d/brief.md" --docs "data/demos/$d/docs" `
        --answers "data/demos/$d/answers.yaml" --out "runs/$d" --styles strict,helpful,checklist
}

& $py -m forgeai compare --run runs/sms_assistant --agent baselines/sms_handwritten.yaml
& $py -m forgeai regress --old-run runs/sms_assistant --docs data/demos/sms_assistant/docs_v2 --out runs/sms_assistant_regression

foreach ($d in "hr_shore", "weather_passage") {
    & $py -m forgeai build --brief "data/rehearsal/$d/brief.md" --docs "data/rehearsal/$d/docs" `
        --out "runs/rehearsal_$d" --styles strict,helpful
}
