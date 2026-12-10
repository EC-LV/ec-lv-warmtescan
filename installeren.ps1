# EC-LV Warmtescan installeren op Windows 10/11 - zonder beheerdersrechten.
#
# Start dit via "Installeren.bat" (dubbelklikken). Wat het doet:
#   1. zoekt Python 3.10-3.13; is dat er niet, dan installeert het Python 3.12 (alleen voor deze gebruiker)
#   2. zet het programma in  %LOCALAPPDATA%\Programs\EC-LV Warmtescan
#   3. maakt daar een eigen Python-omgeving en installeert de benodigde onderdelen (internet nodig)
#   4. controleert of alles werkt
#   5. maakt een snelkoppeling op het bureaublad en in het Startmenu
#   6. meldt het programma aan bij Instellingen > Apps, zodat het daar ook te verwijderen is
#
# Opnieuw uitvoeren met een nieuwere versie = bijwerken. Projecten (map Documenten) en instellingen blijven staan.
# Met -Bijwerken (zo start het programma zelf een update): wacht tot het programma dicht is, vraagt niets
# en start het programma na afloop opnieuw. Bij een fout blijft het venster open.
# Logo en icoon van EC-LV (warmtescan\assets\branding, alleen in de interne zip) gaan naar
# %LOCALAPPDATA%\EC-LV Warmtescan\branding, zodat updates zonder logo ze laten staan.

param([switch]$Bijwerken)

$ErrorActionPreference = 'Stop'
$AppName  = 'EC-LV Warmtescan'
$Src      = $PSScriptRoot
$Dest     = Join-Path $env:LOCALAPPDATA 'Programs\EC-LV Warmtescan'
$AppDir   = Join-Path $Dest 'app'
$Venv     = Join-Path $Dest 'venv'
$BrandDir = Join-Path $env:LOCALAPPDATA 'EC-LV Warmtescan\branding'
$Log      = Join-Path $env:TEMP 'ec-lv-warmtescan-installatie.log'
$PipLog   = Join-Path $env:TEMP 'ec-lv-warmtescan-pip.log'
$PyVersionWanted = '3.12'
$PyInstallerUrl  = 'https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe'
$Steps = 6

try { Start-Transcript -Path $Log -Force | Out-Null } catch { }
$Host.UI.RawUI.WindowTitle = "$AppName installeren"

function Stap([int]$n, [string]$text) {
    Write-Progress -Activity "$AppName installeren" -Status "Stap $n van ${Steps}: $text" -PercentComplete ([int](($n - 1) / $Steps * 100))
    Write-Host ''
    Write-Host "[$n/$Steps] $text" -ForegroundColor Cyan
}

function Klaar-Afsluiten([int]$code) {
    Write-Progress -Activity "$AppName installeren" -Completed
    try { Stop-Transcript | Out-Null } catch { }
    Write-Host ''
    if ($Bijwerken -and $code -eq 0) {
        $pyw = Join-Path $Venv 'Scripts\pythonw.exe'
        if (Test-Path $pyw) { Start-Process -FilePath $pyw -ArgumentList '"main.py"' -WorkingDirectory $AppDir }
        Write-Host 'Het programma start opnieuw. Dit venster sluit vanzelf.'
        Start-Sleep -Seconds 3
        exit 0
    }
    Read-Host 'Druk op Enter om dit venster te sluiten'
    exit $code
}

function Fout([string]$msg) {
    Write-Host ''
    Write-Host "FOUT: $msg" -ForegroundColor Red
    Write-Host ''
    Write-Host 'Er is niets aan uw computer kapotgemaakt. Stuur bij vragen dit logbestand mee:'
    Write-Host "  $Log"
    if (Test-Path $PipLog) { Write-Host "  $PipLog" }
    Klaar-Afsluiten 1
}

# Versie van een python.exe als "3.12", of $null als het geen werkende Python is.
function Get-PyVersion([string]$exe) {
    $ErrorActionPreference = 'Continue'    # Windows PowerShell 5.1: stderr van een programma mag hier geen stop geven
    if (-not $exe -or -not (Test-Path $exe)) { return $null }
    if ($exe -like '*\WindowsApps\*') { return $null }      # snelkoppeling naar de Microsoft Store, geen echte Python
    try {
        $v = & $exe -c "import sys; print('%d.%d' % sys.version_info[:2])" 2>$null
        if ($LASTEXITCODE -eq 0 -and $v) { return ($v | Select-Object -First 1).Trim() }
    } catch { }
    return $null
}

function Test-PyOk([string]$ver) {
    if (-not $ver) { return $false }
    $p = $ver.Split('.')
    return ([int]$p[0] -eq 3 -and [int]$p[1] -ge 10 -and [int]$p[1] -le 13)
}

# Zoek een geschikte Python (3.10 t/m 3.13). Voorkeur voor 3.12.
function Find-Python {
    $ErrorActionPreference = 'Continue'
    $cands = New-Object System.Collections.Generic.List[string]
    foreach ($m in @('12', '13', '11', '10')) {
        $cands.Add((Join-Path $env:LOCALAPPDATA "Programs\Python\Python3$m\python.exe"))
        if ($env:ProgramFiles) { $cands.Add((Join-Path $env:ProgramFiles "Python3$m\python.exe")) }
    }
    $py = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($py) {
        foreach ($v in @('3.12', '3.13', '3.11', '3.10')) {
            try {
                $exe = & $py.Source "-$v" -c "import sys; print(sys.executable)" 2>$null
                if ($LASTEXITCODE -eq 0 -and $exe) { $cands.Add(($exe | Select-Object -First 1).Trim()) }
            } catch { }
        }
    }
    foreach ($c in (Get-Command python.exe -All -ErrorAction SilentlyContinue)) { $cands.Add($c.Source) }
    foreach ($c in $cands) {
        $ver = Get-PyVersion $c
        if (Test-PyOk $ver) { return @{ Exe = $c; Version = $ver } }
    }
    return $null
}

Write-Host "=== $AppName installeren ===" -ForegroundColor Green
Write-Host "Doel: $Dest"
if (-not (Test-Path (Join-Path $Src 'warmtescan\__main__.py'))) {
    Fout 'De programmabestanden zijn niet gevonden naast dit script. Pak de zip eerst helemaal uit (rechtsklik > Alles uitpakken) en start daarna Installeren.bat uit de uitgepakte map.'
}
if (-not [Environment]::Is64BitOperatingSystem) { Fout 'Dit programma werkt alleen op 64-bits Windows.' }

# ---------------------------------------------------------------- 1. Python
Stap 1 'Python zoeken'
$python = Find-Python
if ($python) {
    Write-Host "Gevonden: Python $($python.Version) ($($python.Exe))"
} else {
    Write-Host "Geen geschikte Python gevonden; Python $PyVersionWanted wordt nu geinstalleerd (alleen voor deze gebruiker)."
    $winget = Get-Command winget.exe -ErrorAction SilentlyContinue
    if ($winget) {
        Write-Host 'Installeren via winget...'
        & $winget.Source install -e --id Python.Python.3.12 --scope user --silent --accept-package-agreements --accept-source-agreements
        $python = Find-Python
    }
    if (-not $python) {
        Write-Host 'Installeren via python.org...'
        try {
            [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
            $tmp = Join-Path $env:TEMP 'python-installer.exe'
            $old = $ProgressPreference; $ProgressPreference = 'SilentlyContinue'    # anders is downloaden erg traag
            Invoke-WebRequest -Uri $PyInstallerUrl -OutFile $tmp -UseBasicParsing
            $ProgressPreference = $old
            $proc = Start-Process -FilePath $tmp -Wait -PassThru -ArgumentList @(
                '/quiet', 'InstallAllUsers=0', 'PrependPath=0', 'Include_launcher=1', 'InstallLauncherAllUsers=0',
                'Include_test=0', 'Include_doc=0', 'Include_tcltk=0', 'Shortcuts=0')
            Remove-Item $tmp -Force -ErrorAction SilentlyContinue
            if ($proc.ExitCode -ne 0) { Write-Host "Python-installatie gaf code $($proc.ExitCode)." }
        } catch {
            Fout "Python kon niet worden gedownload of geinstalleerd: $($_.Exception.Message). Controleer de internetverbinding."
        }
        $python = Find-Python
    }
    if (-not $python) { Fout 'Python is niet goed geinstalleerd. Installeer Python 3.12 handmatig via python.org en start dit script opnieuw.' }
    Write-Host "Geinstalleerd: Python $($python.Version)"
}

# ---------------------------------------------------------------- 2. programmabestanden
Stap 2 'Programmabestanden kopieren'
function Get-AppProcess {
    Get-Process pythonw, python -ErrorAction SilentlyContinue |
        Where-Object { $_.Path -and $_.Path.StartsWith($Venv, [StringComparison]::OrdinalIgnoreCase) }
}
if ($Bijwerken) {
    for ($i = 0; $i -lt 60 -and (Get-AppProcess); $i++) { Start-Sleep -Seconds 1 }   # programma sluit zichzelf
}
if (Get-AppProcess) { Fout "$AppName is nog geopend. Sluit het programma en start de installatie opnieuw." }
New-Item -ItemType Directory -Force -Path $Dest | Out-Null
if (Test-Path $AppDir) { Remove-Item $AppDir -Recurse -Force }
New-Item -ItemType Directory -Force -Path $AppDir | Out-Null
foreach ($item in @('warmtescan', 'main.py', 'requirements.txt', 'README.md')) {
    $p = Join-Path $Src $item
    if (Test-Path $p) { Copy-Item $p -Destination $AppDir -Recurse -Force }
}
Get-ChildItem $AppDir -Recurse -Directory -Filter '__pycache__' | Remove-Item -Recurse -Force -ErrorAction SilentlyContinue
$SrcBrand = Join-Path $AppDir 'warmtescan\assets\branding'
if (Test-Path $SrcBrand) {                     # interne zip: logo en icoon lokaal bewaren, buiten de programmamap
    New-Item -ItemType Directory -Force -Path $BrandDir | Out-Null
    Copy-Item (Join-Path $SrcBrand '*') -Destination $BrandDir -Force
    Remove-Item $SrcBrand -Recurse -Force
    Write-Host "Logo en icoon bewaard in $BrandDir"
}
Copy-Item (Join-Path $Src 'verwijderen.ps1') -Destination $Dest -Force
Get-ChildItem $AppDir -Recurse -File | Unblock-File -ErrorAction SilentlyContinue
Unblock-File (Join-Path $Dest 'verwijderen.ps1') -ErrorAction SilentlyContinue
Write-Host "Gekopieerd naar $AppDir"

# ---------------------------------------------------------------- 3. eigen Python-omgeving + onderdelen
Stap 3 'Onderdelen installeren (dit duurt een paar minuten)'
$VenvPy  = Join-Path $Venv 'Scripts\python.exe'
$VenvPyw = Join-Path $Venv 'Scripts\pythonw.exe'
$venvVer = Get-PyVersion $VenvPy
if ($venvVer -and $venvVer -ne $python.Version) {
    Write-Host "Bestaande omgeving gebruikt Python $venvVer; wordt opnieuw gemaakt."
    Remove-Item $Venv -Recurse -Force
    $venvVer = $null
}
if (-not $venvVer) {
    if (Test-Path $Venv) { Remove-Item $Venv -Recurse -Force }
    & $python.Exe -m venv $Venv
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $VenvPy)) { Fout 'De Python-omgeving kon niet worden gemaakt.' }
}
& $VenvPy -m pip install --upgrade pip --disable-pip-version-check --quiet --log $PipLog
if ($LASTEXITCODE -ne 0) { Fout 'pip kon niet worden bijgewerkt. Controleer de internetverbinding.' }
Write-Host 'Onderdelen downloaden en installeren (PySide6, numpy, reportlab, ...):'
& $VenvPy -m pip install -r (Join-Path $AppDir 'requirements.txt') --disable-pip-version-check --log $PipLog
if ($LASTEXITCODE -ne 0) { Fout 'De onderdelen konden niet worden geinstalleerd. Controleer de internetverbinding.' }

# ---------------------------------------------------------------- 4. controle
Stap 4 'Controleren of alles werkt'
Push-Location $AppDir
$ErrorActionPreference = 'Continue'
$check = & $VenvPy -c "import PySide6.QtWidgets, numpy, PIL, reportlab, docx, astral; import warmtescan.version as v; print(v.APP_VERSION)" 2>&1
$rc = $LASTEXITCODE
$ErrorActionPreference = 'Stop'
Pop-Location
if ($rc -ne 0) { Fout "Het programma start niet: $check" }
$AppVersion = ($check | Select-Object -Last 1).ToString().Trim()
Write-Host "In orde: $AppName $AppVersion"

# ---------------------------------------------------------------- 5. snelkoppelingen
Stap 5 'Snelkoppelingen maken'
$Icon = Join-Path $BrandDir 'icon.ico'
if (-not (Test-Path $Icon)) { $Icon = Join-Path $AppDir 'warmtescan\assets\app_icon.ico' }
$ws = New-Object -ComObject WScript.Shell
function New-Link([string]$path, [string]$target, [string]$arguments, [string]$descr, [string]$workdir = $AppDir) {
    $l = $ws.CreateShortcut($path)
    $l.TargetPath = $target
    $l.Arguments = $arguments
    $l.WorkingDirectory = $workdir
    $l.IconLocation = "$Icon,0"
    $l.Description = $descr
    $l.Save()
}
$Desktop  = [Environment]::GetFolderPath('Desktop')
$StartDir = Join-Path ([Environment]::GetFolderPath('Programs')) $AppName
New-Item -ItemType Directory -Force -Path $StartDir | Out-Null
$MainPy = Join-Path $AppDir 'main.py'
New-Link (Join-Path $Desktop "$AppName.lnk") $VenvPyw "`"$MainPy`"" 'Warmtescan-rapporten maken'
New-Link (Join-Path $StartDir "$AppName.lnk") $VenvPyw "`"$MainPy`"" 'Warmtescan-rapporten maken'
$Uninst = Join-Path $Dest 'verwijderen.ps1'
$PsExe  = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
New-Link (Join-Path $StartDir "$AppName verwijderen.lnk") $PsExe "-NoProfile -ExecutionPolicy Bypass -File `"$Uninst`"" "$AppName verwijderen" $env:USERPROFILE
# voor probleemoplossing: start met een zichtbaar venster waarin foutmeldingen verschijnen
Set-Content -Path (Join-Path $Dest 'starten-met-foutmeldingen.bat') -Encoding ASCII -Value @(
    '@echo off', 'cd /d "%~dp0app"', '"%~dp0venv\Scripts\python.exe" main.py', 'pause')
Write-Host "Bureaublad: $AppName"
Write-Host "Startmenu:  $AppName (en '$AppName verwijderen')"

# ---------------------------------------------------------------- 6. aanmelden bij Instellingen > Apps
Stap 6 'Aanmelden bij Instellingen > Apps'
$key = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Uninstall\ECLV-Warmtescan'
New-Item -Path $key -Force | Out-Null
$size = [int]((Get-ChildItem $Dest -Recurse -File -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum / 1KB)
$vals = @{
    DisplayName     = $AppName
    DisplayVersion  = $AppVersion
    Publisher       = 'Energy Common Leidschendam-Voorburg'
    DisplayIcon     = $Icon
    InstallLocation = $Dest
    UninstallString = "`"$PsExe`" -NoProfile -ExecutionPolicy Bypass -File `"$Uninst`""
}
foreach ($k in $vals.Keys) { New-ItemProperty -Path $key -Name $k -Value $vals[$k] -PropertyType String -Force | Out-Null }
New-ItemProperty -Path $key -Name NoModify -Value 1 -PropertyType DWord -Force | Out-Null
New-ItemProperty -Path $key -Name NoRepair -Value 1 -PropertyType DWord -Force | Out-Null
New-ItemProperty -Path $key -Name EstimatedSize -Value $size -PropertyType DWord -Force | Out-Null

Write-Host ''
Write-Host "Klaar! $AppName $AppVersion is geinstalleerd." -ForegroundColor Green
Write-Host 'Start het programma met het icoon op het bureaublad.'
Write-Host 'Projecten en instellingen blijven bewaard als u later een nieuwe versie installeert.'
Klaar-Afsluiten 0
