# runs the two demo builds one after the other (free-tier rate limits are per model, so in parallel
# they'd just fight over the same quota). logs go to runs_<name>.log
$env:PYTHONIOENCODING = "utf-8"
$env:PYTHONUNBUFFERED = "1"
$env:COLUMNS = "160"
$py = ".\.venv\Scripts\python.exe"
foreach ($d in $args) {
    if (Test-Path "runs\$d") { Remove-Item -Recurse -Force "runs\$d" }
    & $py -m forgeai build --brief "data/demos/$d/brief.md" --docs "data/demos/$d/docs" `
        --answers "data/demos/$d/answers.yaml" --out "runs/$d" --styles strict,helpful,checklist *> "runs_$d.log"
    "$d exit=$LASTEXITCODE" | Out-File -Append runs_status.log
}
