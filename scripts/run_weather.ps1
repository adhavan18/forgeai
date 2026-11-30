$env:PYTHONIOENCODING = "utf-8"; $env:PYTHONUNBUFFERED = "1"; $env:COLUMNS = "160"; $env:FORGE_WORKERS = "4"
$py = ".\.venv\Scripts\python.exe"
while (Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -match "run_sms_chain.ps1" }) { Start-Sleep 20 }
if (Test-Path "runs\rehearsal_weather_passage") { Remove-Item -Recurse -Force "runs\rehearsal_weather_passage" }
$t = Get-Date
& $py -m forgeai build --brief data/rehearsal/weather_passage/brief.md --docs data/rehearsal/weather_passage/docs --out runs/rehearsal_weather_passage --styles strict,helpful --judge-audit-cases 3 *> runs_rehearsal_weather_passage.log
"$((Get-Date).ToString('HH:mm:ss')) rehearsal_weather_passage exit=$LASTEXITCODE ($([int]((Get-Date) - $t).TotalMinutes) min)" | Out-File -Append runs_status.log