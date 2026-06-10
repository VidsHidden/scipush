param(
    [string]$TaskName = "PersonalLiteraturePush",
    [string]$Time = "08:30",
    [string]$ProjectDir = $PSScriptRoot
)

$python = (Get-Command python).Source
$script = Join-Path $ProjectDir "literature_push.py"
$config = Join-Path $ProjectDir "config.toml"
$logDir = Join-Path $ProjectDir "logs"
New-Item -ItemType Directory -Force -Path $logDir | Out-Null

$argument = "`"$script`" --config `"$config`""
$action = New-ScheduledTaskAction -Execute $python -Argument $argument -WorkingDirectory $ProjectDir
$trigger = New-ScheduledTaskTrigger -Daily -At $Time
$settings = New-ScheduledTaskSettingsSet -Compatibility Win8 -StartWhenAvailable

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Description "Daily personalized PubMed literature push" `
    -Force

Write-Host "Scheduled task '$TaskName' registered at $Time."

