# تثبيت عين (النافذة) على ويندوز من ملف zip موجود على الجهاز.
# مفيش أي تنزيل من النت: الملف بيتنزّل بإيد محمد من صفحة النسخة، والسكربت
# بيثبّته من الجهاز. مفيش أدمن، ومفيش حاجة بره مجلد المستخدم.
# ده تثبيت النافذة بس. ain نفسه (المحرّك) ليه install.ps1 في جذر المستودع،
# وده ما بيلمسوش.
param(
  [string]$ZipPath = '',
  [string]$ShaPath = ''
)

$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}
$target = Join-Path $env:LOCALAPPDATA 'Ain'

function Fail($msg) {
  Write-Host ''
  Write-Host "مش هينفع نكمّل: $msg" -ForegroundColor Red
  Write-Host 'مفيش حاجة اتغيرت على جهازك.' -ForegroundColor Yellow
  exit 1
}

if ([string]::IsNullOrWhiteSpace($ZipPath)) {
  $here = Split-Path -Parent $MyInvocation.MyCommand.Path
  # اسم الملف في صفحة النسخة بيشيل رقم الإصدار (Ain-App-0.1.0.zip)، فبنقبل
  # الاسم المرقّم زي ما هو بدل ما نطلب من محمد يعيد تسميته.
  $guess = Join-Path $here 'Ain-App.zip'
  if (-not (Test-Path $guess)) {
    $any = Get-ChildItem -Path $here -Filter 'Ain-App-*.zip' -ErrorAction SilentlyContinue | Sort-Object LastWriteTime -Descending | Select-Object -First 1
    if ($any) { $guess = $any.FullName }
  }
  if (Test-Path $guess) { $ZipPath = $guess }
  else { Fail 'مفيش ملف Ain-App.zip (أو Ain-App-<رقم>.zip) جنب السكربت. حطّه جنبه، أو اكتب مساره: -ZipPath "D:\path\Ain-App-0.1.0.zip"' }
}
if (-not (Test-Path $ZipPath)) { Fail "الملف مش موجود في المسار ده: $ZipPath" }
$ZipPath = (Resolve-Path $ZipPath).Path
Write-Host "بلاقي الملف: $ZipPath" -ForegroundColor Cyan

if ([string]::IsNullOrWhiteSpace($ShaPath)) {
  $shaGuess = "$ZipPath.sha256"
  if (Test-Path $shaGuess) { $ShaPath = $shaGuess }
}
if (-not [string]::IsNullOrWhiteSpace($ShaPath) -and (Test-Path $ShaPath)) {
  $expected = ((Get-Content $ShaPath -Raw) -split '\s+')[0].ToLower()
  $actual = (Get-FileHash -Path $ZipPath -Algorithm SHA256).Hash.ToLower()
  if ($expected -ne $actual) { Fail 'الملف مش مطابق للبصمة اللي جنبه. مش هيتفك ولا هيتثبت.' }
  Write-Host 'البصمة مطابقة.' -ForegroundColor Green
} else {
  Write-Host 'مفيش ملف بصمة (sha256) جنب الملف — هيكمّل من غير تحقق.' -ForegroundColor Yellow
}

$exe = Join-Path $target 'Ain\Ain.exe'
if (Test-Path (Join-Path $target 'Ain')) {
  $backup = Join-Path $target ('backup-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
  Write-Host 'فيه نسخة قديمة — بنعمل نسخة احتياطية قبل ما نحدّث.' -ForegroundColor Yellow
  try { Move-Item -Path (Join-Path $target 'Ain') -Destination $backup }
  catch { Fail 'مش قادر أعمل نسخة احتياطية من النسخة القديمة. قفل البرنامج الأول وجرب تاني.' }
}

New-Item -ItemType Directory -Force $target | Out-Null
try { Expand-Archive -Path $ZipPath -DestinationPath $target -Force }
catch { Fail 'فك الضغط فشل. اتأكد إن الملف كامل (نزّله تاني) وجرب.' }
if (-not (Test-Path $exe)) {
  $found = Get-ChildItem -Path $target -Filter 'Ain.exe' -Recurse -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($found) { $exe = $found.FullName } else { Fail 'بعد فك الضغط مفيش Ain.exe جوه الملف.' }
}

# الاختصار باسم إنجليزي على القرص: العربي مكانه الرسائل وعنوان النافذة.
function New-AinShortcut([string]$folder) {
  if ([string]::IsNullOrWhiteSpace($folder) -or -not (Test-Path $folder)) { throw 'المجلد مش متاح على الجهاز ده' }
  $lnk = Join-Path $folder 'Ain.lnk'
  $ws = New-Object -ComObject WScript.Shell
  $sc = $ws.CreateShortcut($lnk)
  $sc.TargetPath = $exe
  $sc.WorkingDirectory = Split-Path $exe
  $sc.IconLocation = $exe
  $sc.Description = 'عين — الحس على اللابتوب'
  $sc.Save()
  if (-not (Test-Path $lnk)) { throw 'الملف ما اتكتبش على القرص' }
  return $lnk
}

$shortcutMade = $null
$desktop = [Environment]::GetFolderPath('Desktop')
try { $shortcutMade = New-AinShortcut $desktop } catch { $shortcutMade = $null }
if ($shortcutMade) { Write-Host "الاختصار اتعمل على الديسكتوب: $shortcutMade" -ForegroundColor Green }
else {
  Write-Host 'الاختصار ما اتعملش، بس البرنامج متثبت. افتحه من المسار ده:' -ForegroundColor Yellow
  Write-Host "  $exe" -ForegroundColor Yellow
}

Write-Host 'بنفتح البرنامج…' -ForegroundColor Cyan
Start-Process -FilePath $exe
Write-Host 'خلص.' -ForegroundColor Green
