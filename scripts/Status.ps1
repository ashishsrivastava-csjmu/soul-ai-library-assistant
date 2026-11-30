# SOUL AI - Smart Library Assistant: AI assistant and live OPAC for libraries running SOUL
# Copyright (C) 2025-2026 Ashish Kumar Srivastava, Central Library, Chhatrapati Shahu Ji Maharaj University, Kanpur
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, either version 3
# of the License, or (at your option) any later version. It is distributed WITHOUT ANY WARRANTY;
# see the LICENSE file for details.
$Root = Split-Path -Parent (Split-Path -Parent $PSCommandPath)
$TaskName = "CSJMU Library AI Assistant"
$HP = 8000; $SP = 8443
if (Test-Path (Join-Path $Root "ports.txt")) { $p = (Get-Content (Join-Path $Root "ports.txt") | Select-Object -First 1) -split "\s+"; if ($p.Count -ge 2) { $HP = [int]$p[0]; $SP = [int]$p[1] } }
Write-Host "SOUL AI - Smart Library Assistant - status" -ForegroundColor Yellow
Write-Host "-------------------------------------------"
$t = cmd /c "schtasks /Query /TN `"$TaskName`" /FO LIST 2>nul" | Select-String "^Status"
Write-Host ("Service task  : " + ($(if ($t) { ($t -split ":")[1].Trim() } else { "NOT INSTALLED" })))
$procs = Get-CimInstance Win32_Process | Where-Object { $_.Name -match "^python(w)?\.exe$" -and ($_.CommandLine -match [regex]::Escape($Root) -or $_.CommandLine -match "uvicorn app\.main:app") }
Write-Host ("Server process: " + $(if ($procs) { "running (PID " + (($procs | ForEach-Object { $_.ProcessId }) -join ", ") + ")" } else { "not running" }))
try { $r = Invoke-RestMethod "http://localhost:$HP/api/health" -TimeoutSec 5; Write-Host "HTTP  $HP     : OK" } catch { Write-Host "HTTP  $HP     : NOT RESPONDING" -ForegroundColor Red }
try {
    [Net.ServicePointManager]::ServerCertificateValidationCallback = { $true }
    $r = Invoke-RestMethod "https://localhost:$SP/api/health" -TimeoutSec 5; Write-Host "HTTPS $SP     : OK (voice input available on other PCs)"
} catch { Write-Host "HTTPS $SP     : not responding (no certificate? run Install.bat again)" -ForegroundColor Yellow }
try {
    $h = Invoke-RestMethod "http://localhost:$HP/api/health" -TimeoutSec 8
    Write-Host ("SOUL database : " + $h.soul_db + $(if ($h.odbc_driver) { " (driver: " + $h.odbc_driver + ")" } else { "" }))
    if ($h.soul_db -ne "connected") { Write-Host ("                " + $h.db_error) -ForegroundColor Red }
    Write-Host ("E-mail codes  : " + $(if ($h.email_otp) { "configured" } else { "NOT configured - set SMTP_USER / SMTP_PASS in .env" }))
    Write-Host ("Knowledge     : " + $h.knowledge_entries + " entries")
} catch {}
$ips = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object { $_.IPAddress -notmatch "^(127\.|169\.254\.)" } | ForEach-Object { $_.IPAddress }
foreach ($ip in $ips) { Write-Host "Portal        : https://${ip}:$SP/portal" }
Write-Host "Logs          : $Root\logs\service.log"
Write-Host ""
Write-Host "Last lines of logs\service.log:" -ForegroundColor DarkGray
if (Test-Path (Join-Path $Root "logs\service.log")) { Get-Content (Join-Path $Root "logs\service.log") -Tail 8 }
