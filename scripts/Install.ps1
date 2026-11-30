# SOUL AI - Smart Library Assistant: AI assistant and live OPAC for libraries running SOUL
# Copyright (C) 2025-2026 Ashish Kumar Srivastava, Central Library, Chhatrapati Shahu Ji Maharaj University, Kanpur
# SPDX-License-Identifier: AGPL-3.0-or-later
#
# This program is free software: you can redistribute it and/or modify it under the terms of the
# GNU Affero General Public License as published by the Free Software Foundation, either version 3
# of the License, or (at your option) any later version. It is distributed WITHOUT ANY WARRANTY;
# see the LICENSE file for details.
# SOUL AI - Smart Library Assistant (CSJMU) - server installer / re-installer. Run through Install.bat as Administrator.
# Installs Python if missing, creates the environment, imports an older installation, writes .env, makes the HTTPS
# certificate, opens the firewall and registers a hidden background service that starts with Windows.
param(
    [string]$ImportFrom = "",
    [switch]$NoPrompt
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent (Split-Path -Parent $PSCommandPath)
Set-Location $Root
$TaskName = "CSJMU Library AI Assistant"
$HttpPort = 8000
$HttpsPort = 8443

function Say($msg, $color = "Cyan") { Write-Host ""; Write-Host "==> $msg" -ForegroundColor $color }
function Quiet([string]$cmdline) {
    $old = $ErrorActionPreference; $ErrorActionPreference = "Continue"
    try { cmd /c "$cmdline >nul 2>&1"; return $LASTEXITCODE } finally { $ErrorActionPreference = $old }
}
function Ask($prompt, $default = "") {
    if ($NoPrompt) { return $default }
    $label = $prompt; if ($default) { $label = "$prompt [$default]" }
    $v = Read-Host $label
    if ([string]::IsNullOrWhiteSpace($v)) { return $default }
    return $v.Trim()
}
function AskSecret($prompt) {
    if ($NoPrompt) { return "" }
    $s = Read-Host $prompt -AsSecureString
    return [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($s))
}

Write-Host "=====================================================" -ForegroundColor Yellow
Write-Host "  SOUL AI - Smart Library Assistant - Installation" -ForegroundColor Yellow
Write-Host "  Central Library, CSJM University, Kanpur" -ForegroundColor Yellow
Write-Host "=====================================================" -ForegroundColor Yellow
Write-Host "Install folder: $Root"
if (-not ([Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
    throw "Please right-click Install.bat and choose 'Run as administrator'."
}

# ------------------------------------------------------------------ helpers
function Download($url, $dest) {
    try {
        [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
        Write-Host "  downloading $url"
        Invoke-WebRequest -Uri $url -OutFile $dest -UseBasicParsing -TimeoutSec 600
        return (Test-Path $dest) -and ((Get-Item $dest).Length -gt 1MB)
    } catch { Write-Host "  download failed: $($_.Exception.Message)" -ForegroundColor DarkYellow; return $false }
}
function RefreshPath { $env:Path = [Environment]::GetEnvironmentVariable("Path", "Machine") + ";" + [Environment]::GetEnvironmentVariable("Path", "User") }
function Find-Python {
    foreach ($cand in @("py -3.12", "py -3.11", "py -3.10", "py -3", "python")) {
        $old = $ErrorActionPreference; $ErrorActionPreference = "Continue"
        try {
            $v = cmd /c "$cand -c `"import sys;print(sys.version_info[0]*100+sys.version_info[1])`" 2>nul"
            if ($LASTEXITCODE -eq 0 -and $v -and [int]"$v".Trim() -ge 310) { return $cand }
        } catch {} finally { $ErrorActionPreference = $old }
    }
    foreach ($exe in @("C:\Program Files\Python312\python.exe", "C:\Program Files\Python311\python.exe", "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe")) {
        if (Test-Path $exe) { return "`"$exe`"" }
    }
    return $null
}

# ------------------------------------------------------------------ 1. Python
Say "Checking Python"
$python = Find-Python
if (-not $python) {
    Say "Python 3 not found - installing it automatically" "Yellow"
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        Quiet "winget install --id Python.Python.3.12 -e --silent --scope machine --accept-package-agreements --accept-source-agreements" | Out-Null
        RefreshPath; $python = Find-Python
    }
    if (-not $python) {
        $pyExe = Join-Path $env:TEMP "python-3.12.10-amd64.exe"
        if (Download "https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe" $pyExe) {
            Write-Host "  installing Python (silent, 2-3 minutes)..."
            Start-Process $pyExe -ArgumentList "/quiet InstallAllUsers=1 PrependPath=1 Include_test=0 Include_launcher=1" -Wait
            RefreshPath; $python = Find-Python
        }
    }
}
if (-not $python) { throw "Python could not be installed automatically. Install Python 3.12 from https://www.python.org/downloads/ (tick 'Add python.exe to PATH') and run Install.bat again." }
Write-Host "Using: $python"

# ------------------------------------------------------------------ 2. SQL Server ODBC driver (to read SOUL)
Say "Checking the SQL Server ODBC driver"
$drivers = @()
try { $drivers = (Get-ItemProperty "HKLM:\SOFTWARE\ODBC\ODBCINST.INI\ODBC Drivers" -ErrorAction Stop).PSObject.Properties | Where-Object { $_.Name -match "SQL Server" } | ForEach-Object { $_.Name } } catch {}
if ($drivers) { Write-Host ("Installed: " + ($drivers -join ", ")) }
else {
    Say "No SQL Server ODBC driver found - installing Microsoft ODBC Driver 18" "Yellow"
    $msi = Join-Path $env:TEMP "msodbcsql18.msi"
    if (Download "https://go.microsoft.com/fwlink/?linkid=2249006" $msi) {
        Start-Process msiexec.exe -ArgumentList "/i `"$msi`" IACCEPTMSODBCSQLLICENSETERMS=YES /qn /norestart" -Wait
        Write-Host "ODBC Driver 18 installed."
    } else { Write-Host "Could not download the driver. Install 'Microsoft ODBC Driver 18 for SQL Server' by hand later; the assistant falls back to the offline catalogue until then." -ForegroundColor Yellow }
}

# ------------------------------------------------------------------ 3. Older copy of THIS app (only its own task/processes)
Say "Checking for an older copy of the assistant"
if ((Quiet "schtasks /Query /TN `"$TaskName`"") -eq 0) {
    $ans = Ask "A scheduled task '$TaskName' already exists (an earlier installation). Replace it with this one? (y/N)" "N"
    if ($ans -match "^y") {
        Quiet "schtasks /End /TN `"$TaskName`"" | Out-Null
        Quiet "schtasks /Delete /TN `"$TaskName`" /F" | Out-Null
        Write-Host "Removed scheduled task '$TaskName'"
    } else { throw "Stopped: the existing '$TaskName' task was kept." }
}
Get-CimInstance Win32_Process | Where-Object { ($_.Name -match "^(python|pythonw)\.exe$") -and ($_.CommandLine -match [regex]::Escape($Root) -or $_.CommandLine -match "uvicorn app\.main:app") } |
    ForEach-Object { Write-Host "Stopping this app's old process $($_.ProcessId)"; Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
$busy = @()
foreach ($p in @($HttpPort, $HttpsPort)) { try { if (Get-NetTCPConnection -LocalPort $p -State Listen -ErrorAction SilentlyContinue) { $busy += $p } } catch {} }
if ($busy) {
    Write-Host "Port(s) $($busy -join ', ') are in use by another program on this server." -ForegroundColor Yellow
    $HttpPort = [int](Ask "HTTP port for the assistant" $(if ($busy -contains 8000) { 8001 } else { 8000 }))
    $HttpsPort = [int](Ask "HTTPS port for the assistant (voice needs https)" $(if ($busy -contains 8443) { 8444 } else { 8443 }))
}
Set-Content -Path (Join-Path $Root "ports.txt") -Value "$HttpPort $HttpsPort" -Encoding ASCII

# ------------------------------------------------------------------ 4. Import from an older installation
if (-not $ImportFrom -and -not $NoPrompt) {
    $ImportFrom = Ask "Folder of the OLD installation to import settings/accounts from (Enter to skip)" ""
}
if ($ImportFrom -and (Test-Path $ImportFrom)) {
    Say "Importing from $ImportFrom"
    $oldRoot = if (Test-Path (Join-Path $ImportFrom "csjmu_library_assistant\app")) { Join-Path $ImportFrom "csjmu_library_assistant" } else { $ImportFrom }
    foreach ($item in @(".env", "data\staff.json", "data\catalogue.csv", "certs", "logs", "knowledge\library.yaml", "knowledge\subjects.yaml")) {
        $src = Join-Path $oldRoot $item; $dst = Join-Path $Root $item
        if (Test-Path $src) {
            if ($item -like "knowledge\*") {
                $ans = Ask "Keep YOUR edited $item from the old installation instead of the packaged one? (y/N)" "N"
                if ($ans -notmatch "^y") { continue }
            }
            New-Item -ItemType Directory -Force -Path (Split-Path -Parent $dst) | Out-Null
            Copy-Item $src $dst -Recurse -Force
            Write-Host "Copied $item"
        }
    }
}

# ------------------------------------------------------------------ 5. Python environment + packages
Say "Creating Python environment and installing packages (needs internet, 2-5 minutes)"
$venv = Join-Path $Root "venv"
if (-not (Test-Path (Join-Path $venv "Scripts\python.exe"))) {
    if ((Quiet "$python -m venv `"$venv`"") -ne 0) { throw "Could not create the virtual environment." }
}
$venvPy = Join-Path $venv "Scripts\python.exe"
$ErrorActionPreference = "Continue"
& $venvPy -m pip install --upgrade pip --quiet 2>&1 | Out-Host
& $venvPy -m pip install -r (Join-Path $Root "requirements.txt") --quiet 2>&1 | Out-Host
& $venvPy -c "import uvicorn, starlette, pyodbc, sklearn, cryptography; print('Python packages OK')" 2>&1 | Out-Host
if ($LASTEXITCODE -ne 0) { $ErrorActionPreference = "Stop"; throw "Python packages could not be installed. Check the internet connection and run Install.bat again." }
$ErrorActionPreference = "Stop"

# ------------------------------------------------------------------ 6. Settings (.env)
Say "Settings"
$envFile = Join-Path $Root ".env"
if (Test-Path $envFile) {
    Write-Host "Existing .env found - keeping it (edit it in Notepad to change anything)."
} else {
    Write-Host "Creating .env - answer a few questions (all can be changed later in $envFile)."
    $t = Get-Content (Join-Path $Root ".env.example") -Raw -Encoding UTF8
    $dbHost = Ask "SOUL SQL Server address (this server = localhost, or the SOUL server name / IP)" "localhost"
    $dbName = Ask "SOUL database name" "SOUL30"
    $dbUser = Ask "SQL login for the assistant (read-only; see README)" "libbot"
    $dbPass = AskSecret "Password of that SQL login"
    $smtpUser = Ask "Library mailbox that sends login codes (Gmail / Google Workspace)" "library@csjmu.ac.in"
    $smtpPass = AskSecret "Google App Password of that mailbox (16 letters; Enter to set later)"
    $staffPw = AskSecret "One-time SETUP password (used once to create the first admin account on /admin)"
    $nitya = Ask "Nitya Soochna address shown on the portal" "http://localhost:3001"
    $token = -join ((48..57 + 65..90 + 97..122) | Get-Random -Count 40 | ForEach-Object { [char]$_ })
    $t = $t -replace "(?m)^SOUL_DB_HOST=.*$", "SOUL_DB_HOST=$dbHost" -replace "(?m)^SOUL_DB_NAME=.*$", "SOUL_DB_NAME=$dbName" `
           -replace "(?m)^SOUL_DB_USER=.*$", "SOUL_DB_USER=$dbUser" -replace "(?m)^SOUL_DB_PASS=.*$", "SOUL_DB_PASS=$dbPass" `
           -replace "(?m)^SMTP_USER=.*$", "SMTP_USER=$smtpUser" -replace "(?m)^SMTP_PASS=.*$", "SMTP_PASS=$smtpPass" `
           -replace "(?m)^STAFF_PASSWORD=.*$", "STAFF_PASSWORD=$staffPw" -replace "(?m)^ADMIN_TOKEN=.*$", "ADMIN_TOKEN=$token" `
           -replace "(?m)^SOUL_MOCK=.*$", "SOUL_MOCK=false"
    if ($t -notmatch "(?m)^NITYA_URL=") { $t += "`r`nNITYA_URL=$nitya`r`n" } else { $t = $t -replace "(?m)^NITYA_URL=.*$", "NITYA_URL=$nitya" }
    [IO.File]::WriteAllText($envFile, $t, (New-Object Text.UTF8Encoding $false))
    Write-Host "Saved $envFile"
}

# ------------------------------------------------------------------ 7. HTTPS certificate (voice input needs https on other PCs)
Say "HTTPS certificate"
$ips = @()
try { $ips = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue | Where-Object { $_.IPAddress -notmatch "^(127\.|169\.254\.)" } | ForEach-Object { $_.IPAddress } } catch {}
if (-not (Test-Path (Join-Path $Root "certs\server.crt"))) {
    $names = Ask "Server address(es) staff will type, separated by spaces" (($ips + @($env:COMPUTERNAME)) -join " ")
    & $venvPy (Join-Path $Root "tools\make_cert.py") ($names -split "\s+") 2>&1 | Out-Host
} else { Write-Host "Existing certificate kept (certs\server.crt)." }

# ------------------------------------------------------------------ 8. Firewall
Say "Opening ports $HttpPort and $HttpsPort on the Windows firewall"
foreach ($p in @($HttpPort, $HttpsPort)) {
    Quiet "netsh advfirewall firewall delete rule name=`"CSJMU Library Assistant ($p)`"" | Out-Null
    Quiet "netsh advfirewall firewall add rule name=`"CSJMU Library Assistant ($p)`" dir=in action=allow protocol=TCP localport=$p" | Out-Null
}
foreach ($r in @(@("CSJMU Library Assistant SMTP 587", "remoteport=587"), @("CSJMU Library Assistant SMTP 465", "remoteport=465"))) {
    Quiet "netsh advfirewall firewall delete rule name=`"$($r[0])`"" | Out-Null
    Quiet "netsh advfirewall firewall add rule name=`"$($r[0])`" dir=out action=allow protocol=TCP $($r[1])" | Out-Null
}

# ------------------------------------------------------------------ 9. Background service (hidden, starts with Windows)
Say "Registering the background service"
$runner = Join-Path $Root "scripts\run_service.bat"
$action = New-ScheduledTaskAction -Execute "cmd.exe" -Argument "/c `"`"$runner`"`"" -WorkingDirectory $Root
$trigger = New-ScheduledTaskTrigger -AtStartup
$settingsTask = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 99 -RestartInterval (New-TimeSpan -Minutes 1) `
    -MultipleInstances IgnoreNew -StartWhenAvailable -Hidden
$principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Settings $settingsTask -Principal $principal -Force | Out-Null
Start-ScheduledTask -TaskName $TaskName
Write-Host "Service registered: starts at boot, no window, restarts itself if it stops."

# ------------------------------------------------------------------ 10. Shortcuts
Say "Creating desktop shortcuts"
$desktop = [Environment]::GetFolderPath("CommonDesktopDirectory")
$ws = New-Object -ComObject WScript.Shell
function Shortcut($name, $target) { $sc = $ws.CreateShortcut((Join-Path $desktop "$name.lnk")); $sc.TargetPath = $target; $sc.WorkingDirectory = $Root; $sc.Save() }
Shortcut "SOUL AI - Library Assistant" "https://localhost:$HttpsPort/portal"
Shortcut "SOUL AI - Status" (Join-Path $Root "Status.bat")

# ------------------------------------------------------------------ 11. Wait and finish
Say "Waiting for the assistant to come up"
$ok = $false
for ($i = 0; $i -lt 40; $i++) {
    Start-Sleep -Seconds 2
    try { $r = Invoke-WebRequest -UseBasicParsing "http://localhost:$HttpPort/api/health" -TimeoutSec 3; if ($r.StatusCode -eq 200) { $ok = $true; break } } catch {}
}
Write-Host ""
Write-Host "=====================================================" -ForegroundColor Green
if ($ok) {
    Write-Host "  Installation complete." -ForegroundColor Green
    Write-Host "  Portal (both apps)        : https://localhost:$HttpsPort/portal   (http://localhost:$HttpPort/portal)" -ForegroundColor Green
    foreach ($ip in $ips) { Write-Host "  On the network            : https://${ip}:$HttpsPort/portal" -ForegroundColor Green }
    Write-Host "  Admin page (create first admin with the setup password): http://localhost:$HttpPort/admin" -ForegroundColor Green
    Write-Host "  Logs: $Root\logs" -ForegroundColor Green
} else {
    Write-Host "  Installed, but the assistant has not answered yet. Run Status.bat in a minute; see logs\service.log" -ForegroundColor Yellow
}
Write-Host "=====================================================" -ForegroundColor Green
