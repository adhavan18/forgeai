$env:PYTHONIOENCODING = "utf-8"; $env:PYTHONUNBUFFERED = "1"; $env:COLUMNS = "160"; $env:FORGE_WORKERS = "4"
$py = ".\.venv\Scripts\python.exe"
function Step($name, [scriptblock]$block) { $t = Get-Date; & $block *> "runs_$name.log"
  "$((Get-Date).ToString('HH:mm:ss')) $name exit=$LASTEXITCODE ($([int]((Get-Date) - $t).TotalMinutes) min)" | Out-File -Append runs_status.log }
while (Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match "run_final.ps1|run_weather.ps1" }) { Start-Sleep 20 }
if (Test-Path "runs\sms_assistant") { Remove-Item -Recurse -Force "runs\sms_assistant" }
Step "sms_assistant" { & $py -m forgeai build --brief data/demos/sms_assistant/brief.md --docs data/demos/sms_assistant/docs --answers data/demos/sms_assistant/answers.yaml --out runs/sms_assistant --styles strict,helpful,checklist }
Step "compare" { & $py -m forgeai compare --run runs/sms_assistant --agent baselines/sms_handwritten.yaml }
if (Test-Path "runs\sms_assistant_regression") { Remove-Item -Recurse -Force "runs\sms_assistant_regression" }
Step "regress" { & $py -m forgeai regress --old-run runs/sms_assistant --docs data/demos/sms_assistant/docs_v2 --out runs/sms_assistant_regression }
"$((Get-Date).ToString('HH:mm:ss')) SMS CHAIN DONE" | Out-File -Append runs_status.log