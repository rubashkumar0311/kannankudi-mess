# install_ceo_tasks.ps1
# ---------------------
# CEO agent-ku 3 scheduled tasks create pannum (09:00, 11:30, 15:10).
# Run:  powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\install_ceo_tasks.ps1
# Remove:  powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\install_ceo_tasks.ps1 -Remove

param([switch]$Remove)

$root = "F:\Rubash Projects\zerodha_algo_bot"
$bat  = Join-Path $root "ceo_agent.bat"

$tasks = @(
    @{ Name = "ZerodhaCEO_Morning"; Arg = "morning"; At = "09:00"; Desc = "CEO pre-market brief" },
    @{ Name = "ZerodhaCEO_Midday";  Arg = "midday";  At = "11:30"; Desc = "CEO midday risk check" },
    @{ Name = "ZerodhaCEO_Close";   Arg = "close";   At = "15:10"; Desc = "CEO team report" }
)

foreach ($t in $tasks) {
    if ($Remove) {
        Unregister-ScheduledTask -TaskName $t.Name -Confirm:$false -ErrorAction SilentlyContinue
        Write-Host "Removed: $($t.Name)"
        continue
    }
    $action  = New-ScheduledTaskAction -Execute $bat -Argument $t.Arg -WorkingDirectory $root
    $trigger = New-ScheduledTaskTrigger -Daily -At $t.At
    $settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -ExecutionTimeLimit (New-TimeSpan -Minutes 10)
    Register-ScheduledTask -TaskName $t.Name -Action $action -Trigger $trigger `
        -Settings $settings -Description $t.Desc -Force | Out-Null
    Write-Host "Created: $($t.Name) at $($t.At) -> $($t.Arg)"
}

if (-not $Remove) {
    Write-Host ""
    Write-Host "Verify: Get-ScheduledTask -TaskName 'ZerodhaCEO_*' | Format-Table TaskName, State"
}
