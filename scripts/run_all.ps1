# reproduces every committed artifact: both demo runs, the human baseline comparison, the regression run, and the
# two rehearsal briefs. needs keys in .env (or ollama). progress: runs_<name>.log, summary: runs_status.log
$env:PYTHONIOENCODING = "utf-8"
$env:PYTHONUNBUFFERED = "1"
$env:COLUMNS = "160"
$py = ".\.venv\Scripts\python.exe"
function Step($name, [scriptblock]$block) {
    $t = Get-Date
    & $block *> "runs_$name.log"
    "$((Get-Date).ToString('HH:mm:ss')) $name exit=$LASTEXITCODE ($([int]((Get-Date) - $t).TotalMinutes) min)" | Out-File -Append runs_status.log
}
foreach ($d in "sms_assistant", "procurement_assistant") {
    if (Test-Path "runs\$d") { Remove-Item -Recurse -Force "runs\$d" }
    Step $d { & $py -m forgeai build --brief "data/demos/$d/brief.md" --docs "data/demos/$d/docs" `
        --answers "data/demos/$d/answers.yaml" --out "runs/$d" --styles strict,helpful,checklist }
}
Step "compare" { & $py -m forgeai compare --run runs/sms_assistant --agent baselines/sms_handwritten.yaml }
if (Test-Path "runs\sms_assistant_regression") { Remove-Item -Recurse -Force "runs\sms_assistant_regression" }
Step "regress" { & $py -m forgeai regress --old-run runs/sms_assistant --docs data/demos/sms_assistant/docs_v2 --out runs/sms_assistant_regression }
foreach ($d in "weather_passage", "hr_shore") {
    if (Test-Path "runs\rehearsal_$d") { Remove-Item -Recurse -Force "runs\rehearsal_$d" }
    Step "rehearsal_$d" { & $py -m forgeai build --brief "data/rehearsal/$d/brief.md" --docs "data/rehearsal/$d/docs" `
        --out "runs/rehearsal_$d" --styles strict,helpful --judge-audit-cases 3 }
}
& $py scripts\summarize.py
"$((Get-Date).ToString('HH:mm:ss')) ALL DONE" | Out-File -Append runs_status.log
