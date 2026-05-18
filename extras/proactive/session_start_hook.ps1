# extras/proactive/session_start_hook.ps1
# Claude Code SessionStart hook — injects pending reminders as additionalContext.
# Compatible with PowerShell 5.1+.

$raw = [System.Console]::In.ReadToEnd()
# stdin contains the SessionStart hook payload; we don't need it for reminder lookup.

$queue = Join-Path $env:USERPROFILE ".claude\loadout\checkin_queue.jsonl"
$lock = $queue + ".lock"

if (-not (Test-Path $queue)) {
    exit 0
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

    $now = [System.DateTime]::UtcNow.ToString("yyyy-MM-ddTHH:mm:ssZ")
    $encoding = New-Object System.Text.UTF8Encoding $false
    $lines = [System.IO.File]::ReadAllLines($queue, $encoding)

    $pending = @()
    $allEntries = @()

    foreach ($line in $lines) {
        $trimmed = $line.Trim()
        if (-not $trimmed) { continue }
        try {
            $entry = $trimmed | ConvertFrom-Json
            $allEntries += $entry
            if ((-not $entry.fired) -and ($entry.scheduled_for -le $now)) {
                $pending += $entry
            }
        } catch {
            # Malformed line — preserve as-is
            $allEntries += $null  # placeholder; handled below
        }
    }

    if ($pending.Count -eq 0) {
        exit 0
    }

    # Limit to 5 to avoid flooding
    $toFire = $pending | Select-Object -First 5
    $firedIds = @{}
    foreach ($r in $toFire) {
        $firedIds[$r.id] = $true
    }

    # Build context text
    $messages = $toFire | ForEach-Object { $_.message }
    # SECURITY: messages injected verbatim. Queue is a trusted channel in v1.
    # See reminders.py module docstring.
    $text = "PROACTIVE CHECK-IN: " + ($messages -join " | ")

    # Emit JSON output for Claude Code
    $out = @{
        hookSpecificOutput = @{
            additionalContext = $text
        }
    } | ConvertTo-Json -Compress
    Write-Output $out

    # Mark fired — rewrite queue atomically
    $tmpFile = $queue + ".tmp"
    $outLines = @()
    # Re-read raw lines to preserve entries we couldn't parse
    $rawLines = [System.IO.File]::ReadAllLines($queue, $encoding)
    foreach ($line in $rawLines) {
        $trimmed = $line.Trim()
        if (-not $trimmed) { continue }
        try {
            $entry = $trimmed | ConvertFrom-Json
            if ($firedIds.ContainsKey($entry.id)) {
                $entry.fired = $true
            }
            # Serialize back — use simple string build to stay PS5.1 compat
            $entryJson = $entry | ConvertTo-Json -Compress
            $outLines += $entryJson
        } catch {
            $outLines += $trimmed
        }
    }

    [System.IO.File]::WriteAllLines($tmpFile, $outLines, $encoding)
    Move-Item -Path $tmpFile -Destination $queue -Force

} finally {
    Remove-Item -Path $lock -Force -ErrorAction SilentlyContinue
}
