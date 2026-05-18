# extras/proactive/stop_hook.ps1
# Claude Code Stop hook — appends a session-followup reminder to the check-in queue.
# Compatible with PowerShell 5.1+. Must exit within 200ms.

$raw = [System.Console]::In.ReadToEnd()
# Discard stdin — we don't need session details for this simple hook
# (session id not used; we just append a timed reminder)

$queue = Join-Path $env:USERPROFILE ".claude\loadout\checkin_queue.jsonl"
$lock = $queue + ".lock"
$dir = Split-Path $queue -Parent
if (-not (Test-Path $dir)) {
    New-Item -ItemType Directory -Path $dir -Force | Out-Null
}

function Acquire-Lock {
    param(
        [string]$lockPath,
        [int]$timeoutSec = 5
    )
    $deadline = (Get-Date).AddSeconds($timeoutSec)
    while ($true) {
        try {
            $null = New-Item -ItemType File -Path $lockPath -ErrorAction Stop
            return
        } catch {
            if ((Get-Date) -gt $deadline) {
                Remove-Item -Path $lockPath -Force -ErrorAction SilentlyContinue
                continue
            }
            Start-Sleep -Milliseconds 5
        }
    }
}

try {
    Acquire-Lock -lockPath $lock

    $scheduled = [System.DateTime]::UtcNow.AddHours(6).ToString("yyyy-MM-ddTHH:mm:ssZ")
    $id = [System.Guid]::NewGuid().ToString()
    $line = "{""id"":""$id"",""scheduled_for"":""$scheduled"",""kind"":""session_followup"",""message"":""Time to check in on your previous Claude session."",""fired"":false}"

    # PS 5.1-compatible UTF-8 no-BOM append
    $encoding = New-Object System.Text.UTF8Encoding $false
    [System.IO.File]::AppendAllText($queue, $line + "`n", $encoding)

} finally {
    Remove-Item -Path $lock -Force -ErrorAction SilentlyContinue
}
