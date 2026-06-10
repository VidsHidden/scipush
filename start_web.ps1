$ErrorActionPreference = "Stop"

$ProjectDir = $PSScriptRoot
Set-Location $ProjectDir

Write-Host "Starting Open Literature Push..."
Write-Host "Project: $ProjectDir"
Write-Host "URL: http://127.0.0.1:5000"
Write-Host ""
Write-Host "Keep this PowerShell window open while using the website."
Write-Host "Press Ctrl+C to stop."
Write-Host ""

python app.py

