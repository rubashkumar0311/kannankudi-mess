# Paper Bot Health Check - watchdog ithu use pannum
# Exit codes: 0 = healthy, 1 = not running, 2 = hung (killed)
$ErrorActionPreference = "SilentlyContinue"
Set-Location -Path $PSScriptRoot

$AlertFile = Join-Path $PSScriptRoot "logs\health_last_alert.txt"

function Send-TelegramAlert {
    param([string]$Text)

    # 10 nimishathukku oru alert mattum (spam thadukka)
    if (Test-Path $AlertFile) {
        try {
            $last = [datetime]::Parse((Get-Content $AlertFile -Raw).Trim())
            if (((Get-Date) - $last).TotalMinutes -lt 10) { return }
        } catch { }
    }

    $envFile = Join-Path $PSScriptRoot ".env"
    if (-not (Test-Path $envFile)) { return }
    $token = $null
    $chat = $null
    foreach ($line in Get-Content $envFile) {
        if ($line -match '^\s*TELEGRAM_BOT_TOKEN\s*=\s*(.+?)\s*$') { $token = $Matches[1].Trim(" `"'") }
        if ($line -match '^\s*TELEGRAM_CHAT_ID\s*=\s*(.+?)\s*$') { $chat = $Matches[1].Trim(" `"'") }
    }
    if (-not $token -or -not $chat) { return }

    try {
        $body = @{ chat_id = $chat; text = $Text } | ConvertTo-Json
        Invoke-RestMethod -Uri "https://api.telegram.org/bot$token/sendMessage" `
            -Method Post -Body $body -ContentType "application/json" -TimeoutSec 15 | Out-Null
        New-Item -ItemType Directory -Force -Path (Split-Path $AlertFile) | Out-Null
        (Get-Date).ToString("o") | Set-Content $AlertFile -Encoding UTF8
    } catch { }
}

# --- 1. Process running? -----------------------------------------------------
$procs = Get-CimInstance Win32_Process -Filter "Name='python.exe'" |
    Where-Object { $_.CommandLine -like "*live_paper_bot.py*" }
if (-not $procs) {
    Send-TelegramAlert "[ALERT] Paper bot running illa. Watchdog restart panren."
    exit 1
}

# --- 2. Market hours-la scan fresh-a? ---------------------------------------
$now = Get-Date
$isWeekday = ($now.DayOfWeek -ne "Saturday") -and ($now.DayOfWeek -ne "Sunday")
$inMarket = $isWeekday -and
    ($now.TimeOfDay -ge [TimeSpan]"09:15:00") -and
    ($now.TimeOfDay -le [TimeSpan]"15:30:00")
if (-not $inMarket) { exit 0 }

$logPath = Join-Path $PSScriptRoot "logs\bot.log"
if (-not (Test-Path $logPath)) {
    $old = Get-ChildItem "logs\bot_*.log" | Sort-Object LastWriteTime | Select-Object -Last 1
    if ($old) { $logPath = $old.FullName }
}
if ($logPath -and (Test-Path $logPath)) {
    $ageMin = ($now - (Get-Item $logPath).LastWriteTime).TotalMinutes
    if ($ageMin -gt 15) {
        Send-TelegramAlert ("[ALERT] Paper bot " + [math]::Round($ageMin, 0) + " min-a scan pannala (stuck). Kill panni restart panren.")
        $procs | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
        Start-Sleep -Seconds 3
        exit 2
    }
}

exit 0
