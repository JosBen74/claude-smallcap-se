# Daglig bevakning. Uppgiften ar avstangd sedan 2026-08-28 efter upprepade fel.
# Veckobrevet ar det som gjorts i ordning; se create-weekly-task.ps1.
# Sokvagen nedan var kvar fran fore filstrukturomlaggningen och ar nu rattad.
$action = New-ScheduledTaskAction -Execute 'C:\Users\josef\Privat\projekt\claude-smallcap-se\run-daily-email.bat' -WorkingDirectory 'C:\Users\josef\Privat\projekt\claude-smallcap-se'
$trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday,Tuesday,Wednesday,Thursday,Friday -At '17:45'
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -RunOnlyIfNetworkAvailable
$principal = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Highest
Register-ScheduledTask -TaskName 'Aktiebevakning-Daglig' -Action $action -Trigger $trigger -Settings $settings -Principal $principal -Force
