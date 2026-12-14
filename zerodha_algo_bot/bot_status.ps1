# Paper Bot Status - double-click Paper_Bot_Status.bat
$ErrorActionPreference = "SilentlyContinue"
Set-Location -Path $PSScriptRoot

function Line { param($t) Write-Host $t }

Line "============================================================"
Line "  ZERODHA PAPER BOT - STATUS"
Line ("  " + (Get-Date -Format "yyyy-MM-dd HH:mm:ss"))
Line "============================================================"

# 1. Bot process
$procs = Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
    Where-Object { $_.CommandLine -like "*live_paper_bot.py*" }
if ($procs) {
    Line ("BOT: RUNNING (PID " + (($procs | ForEach-Object ProcessId) -join ", ") + ")")
} else {
    Line "BOT: NOT RUNNING  <-- watchdog 1 nimishathula restart pannum"
}

# 2. Latest log line
$logPath = Join-Path $PSScriptRoot "logs\bot.log"
if (Test-Path $logPath) {
    $log = Get-Item $logPath
} else {
    $log = Get-ChildItem -Path "logs\bot_*.log" | Sort-Object LastWriteTime | Select-Object -Last 1
}
if ($log) {
    Line ("LOG : " + $log.Name + "  (" + $log.LastWriteTime.ToString("dd-MMM HH:mm") + ")")
    $tail = Get-Content $log.FullName -Tail 3
    foreach ($t in $tail) {
        if ($t.Length -gt 100) { $t = $t.Substring(0, 100) + "..." }
        Line ("      " + $t)
    }
}

# 3. Positions + capital
Line ""
Line "OPEN POSITIONS"
$statePath = Join-Path $PSScriptRoot "paper_positions.json"
if (Test-Path $statePath) {
    $state = Get-Content $statePath -Raw -Encoding UTF8 | ConvertFrom-Json
    foreach ($name in @("Strategy B", "Strategy C")) {
        $s = $state.$name
        $pnl = [double]$s.capital - 10000.0
        Line ("  " + $name + ": capital Rs." + [math]::Round($s.capital, 2) + "  P&L Rs." + [math]::Round($pnl, 2) + "  open " + @($s.positions).Count)
        foreach ($p in @($s.positions)) {
            if ($null -eq $p) { continue }
            Line ("     - " + $p.symbol + "  qty " + $p.shares + "  entry Rs." + [math]::Round($p.entry, 2) + "  stop Rs." + [math]::Round($p.trailing_stop, 2) + "  hold " + $p.hold_days + "d")
        }
    }
} else {
    Line "  (paper_positions.json illa)"
}

# 4. Completed trades summary
Line ""
Line "COMPLETED TRADES"
$csv = Join-Path $PSScriptRoot "paper_trades_log.csv"
if (Test-Path $csv) {
    $rows = Import-Csv $csv
    if (@($rows).Count -eq 0) {
        Line "  (innum trade illa)"
    } else {
        $total = ($rows | Measure-Object -Property pnl -Sum).Sum
        $wins = @($rows | Where-Object { [double]$_.pnl -gt 0 }).Count
        Line ("  Total: " + @($rows).Count + "  Wins: " + $wins + "  Win%: " + [math]::Round(100.0 * $wins / @($rows).Count, 1) + "  Net P&L: Rs." + [math]::Round($total, 2))
        $rows | Select-Object -Last 5 | ForEach-Object {
            Line ("  " + $_.exit_time.Substring(0, [Math]::Min(10, $_.exit_time.Length)) + "  " + $_.strategy + "  " + $_.symbol + "  P&L Rs." + $_.pnl + "  " + $_.reason)
        }
    }
}

Line ""
Line "============================================================"
Line "  Market hours: Mon-Fri 09:15 - 15:30 IST"
Line "============================================================"
