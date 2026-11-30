# second stage: rebuild the sms demo, then everything that depends on it, then the rehearsals.
$env:PYTHONIOENCODING = "utf-8"
$env:PYTHONUNBUFFERED = "1"
$env:COLUMNS = "160"
$py = ".\.venv\Scripts\python.exe"
function Step($name, [scriptblock]$block) {
    $t = Get-Date
    & $block *> "runs_$name.log"
    "$((Get-Date).ToString('HH:mm:ss')) $name exit=$LASTEXITCODE ($([int]((Get-Date) - $t).TotalMinutes) min)" | Out-File -Append runs_status.log
}
if (Test-Path "runs\procurement_assistant") { Remove-Item -Recurse -Force "runs\procurement_assistant" }
Step "procurement_assistant" { & $py -m forgeai build --brief data/demos/procurement_assistant/brief.md --docs data/demos/procurement_assistant/docs `
    --answers data/demos/procurement_assistant/answers.yaml --out runs/procurement_assistant --styles strict,helpful,checklist }
if (Test-Path "runs\sms_assistant") { Remove-Item -Recurse -Force "runs\sms_assistant" }
Step "sms_assistant" { & $py -m forgeai build --brief data/demos/sms_assistant/brief.md --docs data/demos/sms_assistant/docs `
    --answers data/demos/sms_assistant/answers.yaml --out runs/sms_assistant --styles strict,helpful,checklist }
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
