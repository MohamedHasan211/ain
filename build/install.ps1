# Installs Ain (the window app) on Windows from a local zip file.
# Nothing is downloaded: the zip is fetched by hand from the release page, and
# this script installs it from disk. No admin, nothing outside the user profile.
# This installs the window app only. ain itself (the engine) has its own
# install.ps1 at the repository root, and this script never touches it.
param(
  [string]$ZipPath = '',
  [string]$ShaPath = ''
)

$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}
$target = Join-Path $env:LOCALAPPDATA 'Ain'
# Messages are stored as hex code points so this file stays pure ASCII. PowerShell 5.1
# reads a BOM-less file as ANSI, which would mangle Arabic literals; T decodes one string.
function T([string]$hex) {
  if (-not $hex) { return "" }
  return -join ($hex.Trim() -split '\s+' | ForEach-Object { [char][Convert]::ToInt32($_, 16) })
}


function Fail($msg) {
  Write-Host ''
  Write-Host ((T '0645 0634 0020 0647 064A 0646 0641 0639 0020 0646 0643 0645 0651 0644 003A 0020') + $msg) -ForegroundColor Red
  Write-Host (T '0645 0641 064A 0634 0020 062D 0627 062C 0629 0020 0627 062A 063A 064A 0631 062A 0020 0639 0644 0649 0020 062C 0647 0627 0632 0643 002E') -ForegroundColor Yellow
  exit 1
}

if ([string]::IsNullOrWhiteSpace($ZipPath)) {
  $here = Split-Path -Parent $MyInvocation.MyCommand.Path
  # The release asset drops the version from the name (Ain-App-0.1.0.zip), so
  # the versioned name is accepted as-is instead of asking for a rename.
  $guess = Join-Path $here 'Ain-App.zip'
  if (-not (Test-Path $guess)) {
    $any = Get-ChildItem -Path $here -Filter 'Ain-App-*.zip' -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if ($any) { $guess = $any.FullName }
  }
  if (Test-Path $guess) { $ZipPath = $guess }
  else { Fail (T '0645 0641 064A 0634 0020 0645 0644 0641 0020 0041 0069 006E 002D 0041 0070 0070 002E 007A 0069 0070 0020 0028 0623 0648 0020 0041 0069 006E 002D 0041 0070 0070 002D 003C 0631 0642 0645 003E 002E 007A 0069 0070 0029 0020 062C 0646 0628 0020 0627 0644 0633 0643 0631 0628 062A 002E 0020 062D 0637 0651 0647 0020 062C 0646 0628 0647 060C 0020 0623 0648 0020 0627 0643 062A 0628 0020 0645 0633 0627 0631 0647 003A 0020 002D 005A 0069 0070 0050 0061 0074 0068 0020 0022 0044 003A 005C 0070 0061 0074 0068 005C 0041 0069 006E 002D 0041 0070 0070 002D 0030 002E 0031 002E 0030 002E 007A 0069 0070 0022') }
}
if (-not (Test-Path $ZipPath)) { Fail ((T '0627 0644 0645 0644 0641 0020 0645 0634 0020 0645 0648 062C 0648 062F 0020 0641 064A 0020 0627 0644 0645 0633 0627 0631 0020 062F 0647 003A 0020') + $ZipPath) }
$ZipPath = (Resolve-Path $ZipPath).Path
Write-Host ((T '0628 0644 0627 0642 064A 0020 0627 0644 0645 0644 0641 003A 0020') + $ZipPath) -ForegroundColor Cyan

if ([string]::IsNullOrWhiteSpace($ShaPath)) {
  $shaGuess = "$ZipPath.sha256"
  if (Test-Path $shaGuess) { $ShaPath = $shaGuess }
}
if (-not [string]::IsNullOrWhiteSpace($ShaPath) -and (Test-Path $ShaPath)) {
  $expected = ((Get-Content $ShaPath -Raw) -split '\s+')[0].ToLower()
  $actual = (Get-FileHash -Path $ZipPath -Algorithm SHA256).Hash.ToLower()
  if ($expected -ne $actual) { Fail (T '0627 0644 0645 0644 0641 0020 0645 0634 0020 0645 0637 0627 0628 0642 0020 0644 0644 0628 0635 0645 0629 0020 0627 0644 0644 064A 0020 062C 0646 0628 0647 002E 0020 0645 0634 0020 0647 064A 062A 0641 0643 0020 0648 0644 0627 0020 0647 064A 062A 062B 0628 062A 002E') }
  Write-Host (T '0627 0644 0628 0635 0645 0629 0020 0645 0637 0627 0628 0642 0629 002E') -ForegroundColor Green
} else {
  Write-Host (T '0645 0641 064A 0634 0020 0645 0644 0641 0020 0628 0635 0645 0629 0020 0028 0073 0068 0061 0032 0035 0036 0029 0020 062C 0646 0628 0020 0627 0644 0645 0644 0641 0020 2014 0020 0647 064A 0643 0645 0651 0644 0020 0645 0646 0020 063A 064A 0631 0020 062A 062D 0642 0642 002E') -ForegroundColor Yellow
}

$exe = Join-Path $target 'Ain\Ain.exe'
if (Test-Path (Join-Path $target 'Ain')) {
  $backup = Join-Path $target ('backup-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
  Write-Host (T '0641 064A 0647 0020 0646 0633 062E 0629 0020 0642 062F 064A 0645 0629 0020 2014 0020 0628 0646 0639 0645 0644 0020 0646 0633 062E 0629 0020 0627 062D 062A 064A 0627 0637 064A 0629 0020 0642 0628 0644 0020 0645 0627 0020 0646 062D 062F 0651 062B 002E') -ForegroundColor Yellow
  try { Move-Item -Path (Join-Path $target 'Ain') -Destination $backup }
  catch { Fail (T '0645 0634 0020 0642 0627 062F 0631 0020 0623 0639 0645 0644 0020 0646 0633 062E 0629 0020 0627 062D 062A 064A 0627 0637 064A 0629 0020 0645 0646 0020 0627 0644 0646 0633 062E 0629 0020 0627 0644 0642 062F 064A 0645 0629 002E 0020 0642 0641 0644 0020 0627 0644 0628 0631 0646 0627 0645 062C 0020 0627 0644 0623 0648 0644 0020 0648 062C 0631 0628 0020 062A 0627 0646 064A 002E') }
}

New-Item -ItemType Directory -Force $target | Out-Null
try { Expand-Archive -Path $ZipPath -DestinationPath $target -Force }
catch { Fail (T '0641 0643 0020 0627 0644 0636 063A 0637 0020 0641 0634 0644 002E 0020 0627 062A 0623 0643 062F 0020 0625 0646 0020 0627 0644 0645 0644 0641 0020 0643 0627 0645 0644 0020 0028 0646 0632 0651 0644 0647 0020 062A 0627 0646 064A 0029 0020 0648 062C 0631 0628 002E') }
if (-not (Test-Path $exe)) {
  $found = Get-ChildItem -Path $target -Filter 'Ain.exe' -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($found) { $exe = $found.FullName } else { Fail (T '0628 0639 062F 0020 0641 0643 0020 0627 0644 0636 063A 0637 0020 0645 0641 064A 0634 0020 0041 0069 006E 002E 0065 0078 0065 0020 062C 0648 0647 0020 0627 0644 0645 0644 0641 002E') }
}

# The shortcut uses an ASCII name on disk; Arabic lives in the messages and the window title.
function New-AinShortcut([string]$folder) {
  if ([string]::IsNullOrWhiteSpace($folder) -or -not (Test-Path $folder)) { throw (T '0627 0644 0645 062C 0644 062F 0020 0645 0634 0020 0645 062A 0627 062D 0020 0639 0644 0649 0020 0627 0644 062C 0647 0627 0632 0020 062F 0647') }
  $lnk = Join-Path $folder 'Ain.lnk'
  $ws = New-Object -ComObject WScript.Shell
  $sc = $ws.CreateShortcut($lnk)
  $sc.TargetPath = $exe
  $sc.WorkingDirectory = Split-Path $exe
  $sc.IconLocation = $exe
  $sc.Description = (T '0639 064A 0646 0020 2014 0020 0627 0644 062D 0633 0020 0639 0644 0649 0020 0627 0644 0644 0627 0628 062A 0648 0628')
  $sc.Save()
  if (-not (Test-Path $lnk)) { throw (T '0627 0644 0645 0644 0641 0020 0645 0627 0020 0627 062A 0643 062A 0628 0634 0020 0639 0644 0649 0020 0627 0644 0642 0631 0635') }
  return $lnk
}

$shortcutMade = $null
$desktop = [Environment]::GetFolderPath('Desktop')
try { $shortcutMade = New-AinShortcut $desktop } catch { $shortcutMade = $null }
if ($shortcutMade) { Write-Host ((T '0627 0644 0627 062E 062A 0635 0627 0631 0020 0627 062A 0639 0645 0644 0020 0639 0644 0649 0020 0627 0644 062F 064A 0633 0643 062A 0648 0628 003A 0020') + $shortcutMade) -ForegroundColor Green }
else {
  Write-Host (T '0627 0644 0627 062E 062A 0635 0627 0631 0020 0645 0627 0020 0627 062A 0639 0645 0644 0634 060C 0020 0628 0633 0020 0627 0644 0628 0631 0646 0627 0645 062C 0020 0645 062A 062B 0628 062A 002E 0020 0627 0641 062A 062D 0647 0020 0645 0646 0020 0627 0644 0645 0633 0627 0631 0020 062F 0647 003A') -ForegroundColor Yellow
  Write-Host "  $exe" -ForegroundColor Yellow
}

Write-Host (T '0628 0646 0641 062A 062D 0020 0627 0644 0628 0631 0646 0627 0645 062C 2026') -ForegroundColor Cyan
Start-Process -FilePath $exe
Write-Host (T '062E 0644 0635 002E') -ForegroundColor Green
