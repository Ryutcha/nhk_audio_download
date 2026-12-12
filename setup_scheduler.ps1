param(
    [ValidateSet("Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday")]
    [string]$DayOfWeek = "Sunday",
    [string]$Time = "21:00"
)

$ErrorActionPreference = "Stop"

$TaskName = "NHK_Radio_Auto_Download"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$BatPath = Join-Path $ScriptDir "run_download.bat"

if (-not (Test-Path $BatPath)) {
    Write-Error "run_download.bat が見つかりません: $BatPath"
    exit 1
}

$Action = New-ScheduledTaskAction -Execute "cmd.exe" -Argument "/c `"$BatPath`"" -WorkingDirectory $ScriptDir
$Trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek $DayOfWeek -At $Time
$Settings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit (New-TimeSpan -Hours 1)

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $Action `
    -Trigger $Trigger `
    -Settings $Settings `
    -Description "毎週NHKラジオ語学番組の音声を自動ダウンロードします" `
    -Force | Out-Null

Write-Host "タスクスケジューラに登録しました!" -ForegroundColor Green
Write-Host "  タスク名 : $TaskName"
Write-Host "  スケジュール: 毎週 $DayOfWeek $Time (PCオフ時は次回起動時に自動実行)"
Write-Host "  実行ファイル: $BatPath"
Write-Host ""
Write-Host "今すぐテスト実行したい場合:"
Write-Host "  Start-ScheduledTask -TaskName '$TaskName'"
