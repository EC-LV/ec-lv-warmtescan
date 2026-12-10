# EC-LV Warmtescan verwijderen. Projecten (map Documenten\EC-LV Warmtescans) en Python zelf blijven staan.

$ErrorActionPreference = 'Continue'
$AppName = 'EC-LV Warmtescan'
$Dest    = Join-Path $env:LOCALAPPDATA 'Programs\EC-LV Warmtescan'
$Host.UI.RawUI.WindowTitle = "$AppName verwijderen"

Write-Host "=== $AppName verwijderen ===" -ForegroundColor Yellow
Write-Host 'Uw projecten en rapporten (map Documenten) blijven bewaard.'
$a = Read-Host 'Wilt u het programma verwijderen? (j/n)'
if ($a -notmatch '^[jJyY]') { Write-Host 'Niets verwijderd.'; Start-Sleep 2; exit 0 }

$running = Get-Process pythonw, python -ErrorAction SilentlyContinue |
    Where-Object { $_.Path -and $_.Path.StartsWith($Dest, [StringComparison]::OrdinalIgnoreCase) }
if ($running) {
    Write-Host "$AppName is nog geopend. Sluit het programma en probeer opnieuw." -ForegroundColor Red
    Read-Host 'Druk op Enter om te sluiten'
    exit 1
}

# Niet vanuit de programmamap werken, anders houdt dit venster die map zelf vast.
Set-Location $env:TEMP
[Environment]::CurrentDirectory = $env:TEMP
$links = @(
    (Join-Path ([Environment]::GetFolderPath('Desktop')) "$AppName.lnk"),
    (Join-Path ([Environment]::GetFolderPath('Programs')) $AppName)
)
foreach ($l in $links) { if (Test-Path $l) { Remove-Item $l -Recurse -Force } }
Remove-Item 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\ECLV-Warmtescan' -Recurse -Force -ErrorAction SilentlyContinue
for ($i = 0; $i -lt 5 -and (Test-Path $Dest); $i++) {
    if ($i -gt 0) { Start-Sleep -Seconds 2 }
    Remove-Item $Dest -Recurse -Force -ErrorAction SilentlyContinue
}

if (Test-Path $Dest) {
    Write-Host "Niet alles kon worden verwijderd. Verwijder de map handmatig: $Dest" -ForegroundColor Red
} else {
    Write-Host "$AppName is verwijderd." -ForegroundColor Green
}
Write-Host '(Instellingen zoals opslagmap en tekstgrootte blijven bewaard voor een eventuele nieuwe installatie.)'
Read-Host 'Druk op Enter om te sluiten'
