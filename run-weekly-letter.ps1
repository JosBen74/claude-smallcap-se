# Veckobrev med aktierekommendationer.
#
# Kors sondag kvall. Brevet lases sondag, ordern laggs i Avanza pa mandagen.
#
# Skriptet foljer monster 20260909-001: det mater artefakten pa disken i
# stallet for att lita pa exitkoden, skriver en hjartslagsstampel vid lyckad
# korning, och larmar med en fil pa skrivbordet nar nagot inte levererats.

$ErrorActionPreference = 'Stop'

# PowerShell 5.1 tolkar utdata fran ett native exe med systemets ANSI-kodsida.
# Utan raden nedan blir svenska tecken fran Python mojibake i loggen.
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$OutputEncoding = [System.Text.Encoding]::UTF8

$ProjectDir = 'C:\Users\josef\Privat\projekt\claude-smallcap-se'
$LogFile    = Join-Path $ProjectDir 'logs\weekly-letter.log'
$ReportsDir = Join-Path $ProjectDir 'data\reports'
$StateDir   = 'C:\Users\josef\.claude\state'
$Heartbeat  = Join-Path $StateDir 'aktiebrev-ok.txt'
$AlarmFile  = Join-Path ([Environment]::GetFolderPath('Desktop')) 'PAI-LARM-aktiebrev.txt'

function Write-Log {
    param([string]$Message)
    $stamp = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
    Add-Content -Path $LogFile -Value "[$stamp] $Message" -Encoding utf8
}

function Raise-Alarm {
    param([string]$Reason)
    $stamp = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
    $text = @"
AKTIEBREVET LEVERERADE INTE

Tidpunkt: $stamp
Orsak:    $Reason

Logg: $LogFile

Kor manuellt for att se felet:
  cd $ProjectDir
  python -m app.main weekly --email
"@
    Set-Content -Path $AlarmFile -Value $text -Encoding utf8
    Write-Log "LARM: $Reason"
}

New-Item -ItemType Directory -Force -Path (Split-Path $LogFile) | Out-Null
New-Item -ItemType Directory -Force -Path $StateDir | Out-Null

Write-Log '========== START =========='

# Rakna rapporter fore korningen. Diffen ar facit, inte exitkoden.
$before = 0
if (Test-Path $ReportsDir) {
    $before = (Get-ChildItem -Path $ReportsDir -Filter 'weekly_*.json' -ErrorAction SilentlyContinue).Count
}
Write-Log "Rapporter fore: $before"

Set-Location $ProjectDir

$venv = Join-Path $ProjectDir '.venv\Scripts\Activate.ps1'
if (Test-Path $venv) {
    . $venv
    Write-Log 'Aktiverade venv'
}

$exitCode = 0
try {
    # PS 5.1 turns every stderr line of a native exe into an ErrorRecord with
    # 2>&1; under 'Stop' a harmless yfinance warning aborts the run. The exit
    # code and the report-on-disk check below are the real failure signals.
    $ErrorActionPreference = 'Continue'
    $output = & python -m app.main weekly --email 2>&1 | ForEach-Object { "$_" }
    $exitCode = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    Add-Content -Path $LogFile -Value $output -Encoding utf8
} catch {
    $exitCode = 1
    Write-Log "Undantag: $_"
}

Write-Log "Exitkod: $exitCode"

# Verifiera mot disken. En korning som svarar men inte levererar ar ett hal.
$after = 0
if (Test-Path $ReportsDir) {
    $after = (Get-ChildItem -Path $ReportsDir -Filter 'weekly_*.json' -ErrorAction SilentlyContinue).Count
}
Write-Log "Rapporter efter: $after"

$today = Get-Date -Format 'yyyy-MM-dd'
$expected = Join-Path $ReportsDir "weekly_$today.json"
$reportWritten = Test-Path $expected

if ($exitCode -ne 0) {
    Raise-Alarm "Korningen slutade med exitkod $exitCode"
    exit 1
}

if (-not $reportWritten) {
    Raise-Alarm "Ingen rapport skrevs for $today (vantade $expected)"
    exit 1
}

# Kontrollera att e-posten faktiskt gick ivag. Skriptet skriver ut en rad om
# det lyckades; utan den har brevet inte natt fram aven om analysen gick bra.
$sent = $output | Select-String -Pattern 'Veckobrevet skickat|Rapport skickad' -Quiet
if (-not $sent) {
    Raise-Alarm 'Rapporten skrevs men e-posten bekraftades aldrig som skickad'
    exit 1
}

# Allt levererade. Ta bort larmet, annars slutar det betyda nagot.
if (Test-Path $AlarmFile) {
    Remove-Item $AlarmFile -Force
    Write-Log 'Tidigare larm rensat'
}

Set-Content -Path $Heartbeat -Value (Get-Date -Format 'o') -Encoding utf8
Write-Log 'SUCCESS - brev skickat och rapport verifierad pa disk'
Write-Log '========== SLUT =========='
exit 0
