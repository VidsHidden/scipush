param(
    [string]$TaskName = "OpenLiteraturePushWorker",
    [string]$Time = "08:30",
    [string]$ProjectDir = $PSScriptRoot
)

$python = (Get-Command python).Source
$script = Join-Path $ProjectDir "push_worker.py"
$action = New-ScheduledTaskAction -Execute $python -Argument "`"$script`"" -WorkingDirectory $ProjectDir
$trigger = New-ScheduledTaskTrigger -Daily -At $Time
$settings = New-ScheduledTaskSettingsSet -Compatibility Win8 -StartWhenAvailable

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Description "Send scheduled literature push emails for saved subscriptions" `
    -Force

Write-Host "Scheduled push task '$TaskName' registered at $Time."

