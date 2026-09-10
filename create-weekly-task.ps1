# Registrerar den schemalagda uppgiften for veckobrevet.
#
# Kor som administrator:
#   powershell -ExecutionPolicy Bypass -File create-weekly-task.ps1
#
# Installningarna nedan ar valda for att undvika de fallgropar som redan
# kostat tid en gang: tomt WorkingDirectory startar jobbet i System32 och
# sparrar skrivningar, och batterisparrar dodar korningen pa en barbar dator.

$ProjectDir = 'C:\Users\josef\Privat\projekt\claude-smallcap-se'
$Script     = Join-Path $ProjectDir 'run-weekly-letter.ps1'
$TaskName   = 'Aktiebrev-Veckovis'

if (-not (Test-Path $Script)) {
    Write-Error "Hittar inte $Script"
    exit 1
}

$action = New-ScheduledTaskAction `
    -Execute 'powershell.exe' `
    -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$Script`"" `
    -WorkingDirectory $ProjectDir

# Sondag 18:00. Brevet lases pa kvallen, ordern laggs pa mandagen.
$trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Sunday -At '18:00'

$settings = New-ScheduledTaskSettingsSet `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries `
    -StartWhenAvailable `
    -RunOnlyIfNetworkAvailable `
    -ExecutionTimeLimit (New-TimeSpan -Minutes 30)

$principal = New-ScheduledTaskPrincipal `
    -UserId $env:USERNAME `
    -LogonType Interactive `
    -RunLevel Highest

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Principal $principal `
    -Description 'Veckobrev med aktierekommendationer. Manuell handel i Avanza.' `
    -Force

Write-Host "Uppgiften '$TaskName' registrerad: sondagar 18:00."
Write-Host "Testkor med: Start-ScheduledTask -TaskName '$TaskName'"
