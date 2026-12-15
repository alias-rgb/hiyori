# Creates "Hiyori" shortcuts on the Desktop and in the Start menu, and replaces the "AI Companion" ones from
# before the app was named Hiyori. They start her through "Start Hiyori.vbs" (no console window).
$Root = Split-Path -Parent $PSScriptRoot
$Launcher = Join-Path $Root 'Start Hiyori.vbs'
$Dist = Join-Path $Root 'app\node_modules\electron\dist'
$Icon = Join-Path $Root 'app\assets\icon.ico'
$WScript = Join-Path $env:SystemRoot 'System32\wscript.exe'

if (-not ((Test-Path (Join-Path $Dist 'Hiyori.exe')) -or (Test-Path (Join-Path $Dist 'electron.exe')))) {
  Write-Host "The app runtime is missing in $Dist - run setup first." -ForegroundColor Red
  exit 1
}

$desktop = [Environment]::GetFolderPath('Desktop')
$programs = [Environment]::GetFolderPath('Programs')
$startup = [Environment]::GetFolderPath('Startup')

foreach ($old in @((Join-Path $desktop 'AI Companion.lnk'), (Join-Path $programs 'AI Companion.lnk'))) {
  if (Test-Path $old) { Remove-Item $old; Write-Host "Removed $old" }
}

$targets = @((Join-Path $desktop 'Hiyori.lnk'), (Join-Path $programs 'Hiyori.lnk'))
$oldStartup = Join-Path $startup 'AI Companion.lnk'
if (Test-Path $oldStartup) {   # "Start with Windows" was on: keep it on under the new name
  Remove-Item $oldStartup
  Write-Host "Removed $oldStartup"
  $targets += (Join-Path $startup 'Hiyori.lnk')
}

$shell = New-Object -ComObject WScript.Shell
foreach ($path in $targets) {
  $lnk = $shell.CreateShortcut($path)
  $lnk.TargetPath = $WScript
  $lnk.Arguments = "`"$Launcher`""
  $lnk.WorkingDirectory = $Root
  $lnk.IconLocation = "$Icon,0"
  $lnk.Description = 'Hiyori, your local AI anime companion'
  $lnk.Save()
  Write-Host "Created $path"
}
