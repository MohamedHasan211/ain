# عين (ain) — تثبيت وتحديث من ملف الإصدار، بسطر واحد.
# لازم يتحفظ UTF-8 بعلامة BOM: PowerShell 5.1 بيقرا الملف من غير BOM كـANSI،
# وبايتات العربي بتتحوّل لعلامات تنصيص، فالسكربت كله بيفشل في القراءة.
#
#   $p = Join-Path $env:TEMP 'ain-install.ps1'; irm https://github.com/MohamedHasan211/ain/releases/latest/download/install.ps1 -OutFile $p; powershell -NoProfile -ExecutionPolicy Bypass -File $p
#
# اللي بيعمله، بالترتيب: بينزّل ملف الإصدار (Ain-App-X.Y.Z.zip) وبصمته (.sha256)،
# بيتأكد من البصمة قبل أي حاجة، بيقفل عين لو شغال، بيعمل نسخة احتياطية من
# التثبيت القديم، بيبدّل، بيتأكد إن الجديد بيشتغل فعلًا، وبيرجع يفتح عين.
# لو أي خطوة فشلت، القديم بيرجع زي ما كان، والسكربت بيقول كده.
#
# اللي مابيلمسوش أبدًا: بيانات عين في %USERPROFILE%\.ain (الفهرس، الذاكرة،
# اللوجات، الأهداف، الموديلات). التبديل في فولدر البرنامج بس.
#
# بيشتغل من أي فولدر: كل المسارات بتتحسب من المتغيرات، مفيش أي اعتماد على
# المكان اللي إنت واقف فيه، ومفيش أدوات برّه PowerShell.

# المعاملات كلها اختيارية، والتفسير مكتوب فوق كل واحد في سطر لوحده: العربي
# جوه تعليق في آخر السطر كان بيتقرا كأنه كلام بيطبع في وضع إنجليزي.
#
#   -Version     رقم زي v0.1.2. من غيره: آخر إصدار منشور.
#   -ZipPath     ملف على الجهاز بدل التنزيل (الاختبارات، أو تثبيت من غير نت).
#   -InstallDir  مكان التثبيت. من غيره: %LOCALAPPDATA%\Ain
#   -NoStart     ماتفتحش عين بعد التثبيت.
param(
    [string]$Version = '',
    [string]$ZipPath = '',
    [string]$InstallDir = '',
    [switch]$NoStart
)

$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}

# ------------------------------------------------------------------ اللغة
# عين بيتكلم إنجليزي (ده الافتراضي من 0.1.4). عربي بس لو AIN_LANG=ar.
$AIN_UI_LANG = 'en'
if ($env:AIN_LANG -eq 'ar') { $AIN_UI_LANG = 'ar' }
function Say-Pair {
    param([string]$Ar, [string]$En, [string]$Color = '')
    $text = if ($AIN_UI_LANG -eq 'en') { $En } else { $Ar }
    if ($Color) { Write-Host $text -ForegroundColor $Color } else { Write-Host $text }
}

$Repo = 'MohamedHasan211/ain'
if (-not $InstallDir) { $InstallDir = Join-Path $env:LOCALAPPDATA 'Ain' }
$InstallDir = [IO.Path]::GetFullPath($InstallDir)
$DataDir = Join-Path $env:USERPROFILE '.ain'
$Stamp = (Get-Date).ToUniversalTime().ToString('yyyyMMdd-HHmmss')

# ------------------------------------------------------------------ الحالة اللي بدأنا بيها
$hadInstall = Test-Path (Join-Path $InstallDir 'Ain.exe')
$backupDir = $null
$swapped = $false
$stageDir = Join-Path $env:TEMP ("ain-install-" + $Stamp)

function Stop-Ain {
    $procs = @(Get-Process -Name 'Ain' -ErrorAction SilentlyContinue)
    if (-not $procs) { return $true }
    Say-Pair "بقفل عين اللي شغال (عملية واحدة أو أكتر)..." "Stopping the running Ain..."
    foreach ($p in $procs) { try { $p.CloseMainWindow() | Out-Null } catch {} }
    Start-Sleep -Seconds 2
    $left = @(Get-Process -Name 'Ain' -ErrorAction SilentlyContinue)
    foreach ($p in $left) { try { Stop-Process -Id $p.Id -Force -ErrorAction Stop } catch {} }
    Start-Sleep -Seconds 2
    $still = @(Get-Process -Name 'Ain' -ErrorAction SilentlyContinue)
    if ($still) {
        Say-Pair "عين لسه شغال ومش عايز يقفل. مامسحتش ومابدلتش حاجة." "Ain is still running and will not close. Nothing was swapped." Red
        return $false
    }
    return $true
}

function Restore-Old {
    # الاسترجاع بيعتمد على وجود النسخة الاحتياطية، مش على إن التبديل "نجح":
    # التبديل ممكن يقع في نصه (القديم اتشال والجديد ماتنقلش)، وساعتها القديم
    # لازم يرجع برضه.
    if (-not $backupDir) { return }
    Say-Pair "برجع النسخة القديمة..." "Putting the previous version back..." Yellow
    try {
        if (Test-Path $InstallDir) { Remove-Item -Recurse -Force $InstallDir }
        Move-Item -Path $backupDir -Destination $InstallDir -Force
        $backupDir = $null
        Say-Pair "  رجعت. عين اللي كان شغال هو اللي موجود دلوقت." "  Restored. The previous Ain is in place." Green
    } catch {
        Say-Pair "  مقدرتش أرجّعها أوتوماتيك. النسخة القديمة في: $backupDir" "  Could not restore automatically. The previous version is in: $backupDir" Red
    }
}

try {
    # -------------------------------------------------------------- ١) الملف والبصمة
    $tmp = Join-Path $env:TEMP ("ain-dl-" + $Stamp)
    New-Item -ItemType Directory -Force -Path $tmp | Out-Null
    $zip = $ZipPath
    $shaFile = ''

    if ($zip) {
        if (-not (Test-Path -LiteralPath $zip)) {
            Say-Pair "الملف اللي قلت عليه مش موجود: $zip. مفيش حاجة اتغيرت." "The file you named does not exist: $zip. Nothing was changed." Red
            exit 2
        }
        $shaFile = "$zip.sha256"
        Say-Pair "بستخدم الملف اللي على الجهاز: $zip" "Using the file on this machine: $zip"
    } else {
        $tag = $Version.Trim()
        if ($tag -and $tag -notmatch '^v[0-9]+\.[0-9]+\.[0-9]+$') {
            Say-Pair "رقم الإصدار لازم يكون زي v0.1.2 - اللي وصلني: '$tag'. مفيش حاجة اتغيرت." "The version must look like v0.1.2 - got '$tag'. Nothing was changed." Red
            exit 2
        }
        $baseUrl = if ($tag) { "https://github.com/$Repo/releases/download/$tag" } else { "https://github.com/$Repo/releases/latest/download" }
        $head = ''
        try {
            $head = Invoke-RestMethod -Uri "https://api.github.com/repos/$Repo/releases/latest" -Headers @{ 'User-Agent' = 'ain-installer' } -TimeoutSec 30
        } catch { }
        if (-not $tag) {
            if (-not $head -or -not $head.tag_name) {
                Say-Pair "مقدرتش أعرف آخر إصدار من GitHub. مفيش حاجة اتغيرت. جرّب تاني، أو قول الرقم: -Version v0.1.2" "Could not read the latest release from GitHub. Nothing was changed." Red
                exit 1
            }
            $tag = [string]$head.tag_name
        }
        $ver = $tag.TrimStart('v')
        $zipName = "Ain-App-$ver.zip"
        $zip = Join-Path $tmp $zipName
        $shaUrl = "$baseUrl/$zipName.sha256"
        Say-Pair "بنزّل عين $tag ..." "Downloading Ain $tag ..."
        try {
            Invoke-WebRequest -Uri "$baseUrl/$zipName" -OutFile $zip -UseBasicParsing -TimeoutSec 900
            $shaFile = Join-Path $tmp "$zipName.sha256"
            Invoke-WebRequest -Uri $shaUrl -OutFile $shaFile -UseBasicParsing -TimeoutSec 120
        } catch {
            Say-Pair "التنزيل فشل: $($_.Exception.Message). مفيش حاجة اتغيرت." "The download failed: $($_.Exception.Message). Nothing was changed." Red
            exit 1
        }
    }

    if (-not (Test-Path -LiteralPath $shaFile)) {
        Say-Pair "مفيش بصمة منشورة جنب الملف ($shaFile). مش هسطّب حاجة مش متأكد منها. مفيش حاجة اتغيرت." "There is no published hash next to the file ($shaFile). I will not install something I cannot verify. Nothing was changed." Red
        exit 1
    }
    # صيغة sha256sum: "<البصمة>  <الاسم>". بناخد أول كلمة، ولو مش ٦٤ حرف نرفض.
    $want = ((Get-Content -LiteralPath $shaFile -TotalCount 1) -split '\s+')[0].Trim().ToLower()
    if ($want -notmatch '^[0-9a-f]{64}$') {
        Say-Pair "ملف البصمة مش فيه بصمة sha256 مفهومة. مفيش حاجة اتغيرت." "The hash file does not contain a sha256 I can read. Nothing was changed." Red
        exit 1
    }
    $got = (Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash.ToLower()
    if ($got -ne $want) {
        Say-Pair "البصمة مش مطابقة. المنشور: $want — اللي نزل: $got" "The hash does not match. Published: $want - downloaded: $got" Red
        Say-Pair "مش هفك ملف مش مطابق. مفيش حاجة اتغيرت." "I will not unpack a file that does not match. Nothing was changed." Red
        exit 1
    }
    Say-Pair "  البصمة اتأكدت: $($got.Substring(0,12))..." "  hash verified: $($got.Substring(0,12))..." Green

    # -------------------------------------------------------------- ٢) الفك والتحقق قبل أي تبديل
    New-Item -ItemType Directory -Force -Path $stageDir | Out-Null
    Say-Pair "بفك الملف في مكان مؤقت، ومش بلمس التثبيت القديم لسه." "Unpacking into a temporary folder; the old install is untouched so far."
    try {
        Expand-Archive -LiteralPath $zip -DestinationPath $stageDir -Force
    } catch {
        Say-Pair "فك الضغط فشل: $($_.Exception.Message). مفيش حاجة اتغيرت." "Unpacking failed: $($_.Exception.Message). Nothing was changed." Red
        exit 1
    }
    $newDir = Join-Path $stageDir 'Ain'
    $need = @('Ain.exe', 'resources\app\ui-manifest.json', 'resources\app\engine\ain.py',
              'resources\app\engine\ain_core.py', 'resources\app\python\python.exe',
              'resources\app\package.json')
    $missing = @()
    foreach ($rel in $need) {
        if (-not (Test-Path (Join-Path $newDir $rel))) { $missing += $rel }
    }
    if ($missing.Count -gt 0) {
        Say-Pair "الملف مفيهوش اللي لازم يكون فيه: $($missing -join '، '). مفيش حاجة اتغيرت." "The archive is missing what it must contain: $($missing -join ', '). Nothing was changed." Red
        exit 1
    }
    $newPkg = Get-Content (Join-Path $newDir 'resources\app\package.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    $newVer = [string]$newPkg.version
    Say-Pair "  اللي في الملف: الإصدار $newVer، وفيه المحرّك وبايثون اللي بيشغّله." "  the archive holds version $newVer, with the engine and its own Python." Green

    # -------------------------------------------------------------- ٣) قفل عين
    if (-not (Stop-Ain)) { exit 1 }

    # -------------------------------------------------------------- ٤) نسخة احتياطية
    if ($hadInstall) {
        $backupDir = "$InstallDir-backup-$Stamp"
        Say-Pair "بعمل نسخة احتياطية من التثبيت القديم: $backupDir" "Backing up the previous install: $backupDir"
        try {
            Copy-Item -Path $InstallDir -Destination $backupDir -Recurse -Force
        } catch {
            Say-Pair "النسخة الاحتياطية فشلت: $($_.Exception.Message). مش هبدّل من غير نسخة. مفيش حاجة اتغيرت." "The backup failed: $($_.Exception.Message). I will not swap without one. Nothing was changed." Red
            exit 1
        }
    }

    # -------------------------------------------------------------- ٥) التبديل
    Say-Pair "ببدّل الملفات..." "Swapping the files..."
    try {
        if (Test-Path $InstallDir) { Remove-Item -Recurse -Force $InstallDir }
        Move-Item -Path $newDir -Destination $InstallDir -Force
        $swapped = $true
    } catch {
        Say-Pair "التبديل فشل: $($_.Exception.Message)" "The swap failed: $($_.Exception.Message)" Red
        Restore-Old
        exit 1
    }

    # -------------------------------------------------------------- ٦) التحقق من اللي اتحط
    $py = Join-Path $InstallDir 'resources\app\python\python.exe'
    $engine = Join-Path $InstallDir 'resources\app\engine\ain.py'
    $exe = Join-Path $InstallDir 'Ain.exe'
    $ok = $true
    foreach ($f in @($exe, $py, $engine, (Join-Path $InstallDir 'resources\app\ui-manifest.json'))) {
        if (-not (Test-Path $f)) { $ok = $false; Say-Pair "  ناقص بعد التبديل: $f" "  missing after the swap: $f" Red }
    }
    $engineSays = ''
    if ($ok) {
        # التحقق الحقيقي: المحرّك اللي اتسطّب بيشتغل على بايثون اللي جوه النسخة.
        $old = $ErrorActionPreference
        $ErrorActionPreference = 'Continue'
        $code = 1
        try { $engineSays = ((& $py $engine --version 2>&1) -join ' ').Trim(); $code = $LASTEXITCODE }
        finally { $ErrorActionPreference = $old }
        if ($code -ne 0 -or -not $engineSays) {
            $ok = $false
            Say-Pair "  المحرّك اللي اتسطّب مش بيشتغل (كود $code): $engineSays" "  the installed engine does not run (exit $code): $engineSays" Red
        } else {
            Say-Pair "  المحرّك شغال: $engineSays" "  the engine runs: $engineSays" Green
        }
    }
    if (-not $ok) {
        Say-Pair "التثبيت مش سليم. برجع النسخة القديمة." "The install is not sound. Restoring the previous version." Red
        Restore-Old
        if (-not $backupDir -and (Test-Path $InstallDir)) {
            # مفيش نسخة قديمة ترجع: اللي اتحط بيتشال، عشان مافضلش تثبيت نصّه بايظ.
            try { Remove-Item -Recurse -Force $InstallDir } catch {}
            Say-Pair "  ومفيش نسخة قديمة، فشلت اللي اتحط: مفيش حاجة متسطّبة." "  there was no previous version, so what was placed is gone: nothing is installed." Yellow
        }
        exit 1
    }

    # -------------------------------------------------------------- ٧) أمر ain في الطرفية
    # النسخة دي فيها المحرّك وبايثون بتاعها، فأمر ain بيشتغل من جواها: نفس
    # التثبيت، ومفيش نسخة تانية من الملفات على الجهاز.
    $cmdPath = Join-Path $InstallDir 'ain.cmd'
    # المسار جوه الملف هو %~dp0 (فولدر الملف نفسه) مش مسار مكتوب: مسار فيه
    # عربي بيتلخبط لما يتكتب بترميز، و%~dp0 بيشتغل من أي مكان.
    $cmdBody = "@echo off`r`n`"%~dp0resources\app\python\python.exe`" `"%~dp0resources\app\engine\ain.py`" %*`r`n"
    try {
        [IO.File]::WriteAllText($cmdPath, $cmdBody, (New-Object Text.ASCIIEncoding))
        Say-Pair "  أمر ain: $cmdPath" "  the ain command: $cmdPath"
    } catch {
        Say-Pair "  مفيش أمر ain (مش مشكلة للنافذة): $($_.Exception.Message)" "  no ain command (the window is not affected): $($_.Exception.Message)" Yellow
    }
    $userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
    if (-not $userPath) { $userPath = '' }
    $segs = @($userPath -split ';' | Where-Object { $_ })
    if (-not ($segs | Where-Object { $_.TrimEnd('\') -ieq $InstallDir.TrimEnd('\') })) {
        [Environment]::SetEnvironmentVariable('Path', (($userPath.TrimEnd(';') + ';' + $InstallDir).TrimStart(';')), 'User')
        Say-Pair "  اتضاف للـ PATH: $InstallDir (نافذة جديدة تشوفه)" "  added to PATH: $InstallDir (a new window sees it)" 
    }
    $env:Path = $env:Path + ';' + $InstallDir

    # -------------------------------------------------------------- ٨) النسخ الاحتياطية القديمة
    try {
        $oldBackups = @(Get-ChildItem -Path (Split-Path $InstallDir -Parent) -Filter ((Split-Path $InstallDir -Leaf) + '-backup-*') -Directory -ErrorAction SilentlyContinue |
                 Sort-Object Name -Descending)
        if ($oldBackups.Count -gt 2) {
            foreach ($b in $oldBackups[2..($oldBackups.Count - 1)]) {
                Remove-Item -Recurse -Force $b.FullName
                Say-Pair "  شلت نسخة احتياطية قديمة: $($b.Name)" "  removed an older backup: $($b.Name)"
            }
        }
    } catch { }

    # -------------------------------------------------------------- ٩) الفتح من جديد
    if (-not $NoStart) {
        try {
            Start-Process -FilePath $exe | Out-Null
            Say-Pair "  عين اتفتح." "  Ain is running." Green
        } catch {
            Say-Pair "  مش قادر أفتح عين أوتوماتيك: $($_.Exception.Message). افتحه من: $exe" "  could not start Ain: $($_.Exception.Message). Open it from: $exe" Yellow
        }
    }

    # -------------------------------------------------------------- ١٠) الخلاصة
    Write-Host ''
    Say-Pair "عين اتثبت: الإصدار $newVer في $InstallDir" "Ain is installed: version $newVer in $InstallDir" Green
    if ($backupDir) { Say-Pair "  النسخة اللي قبله محفوظة في: $backupDir (لو حبيت ترجعها، اقفل عين وانقلها مكانه)" "  the previous one is kept in: $backupDir" }
    Say-Pair "  بياناتك مااتلمستش: $DataDir زي ما هي (الفهرس والذاكرة واللوجات والأهداف)" "  your data was not touched: $DataDir is as it was"
    Say-Pair "  اللي اتغير: فولدر البرنامج بس، والنسخة القديمة محفوظة جنبه." "  what changed: the program folder only, with the old one kept next to it"
    Say-Pair "  الأمر في الطرفية: ain status (في نافذة جديدة)" "  the command: ain status (in a new window)"
    Say-Pair "  ومفيش حاجة اتسجلت تشتغل لوحدها: مفيش مهمة مجدولة، ومفيش حاجة في Run. لو عايزها: ain auto setup" "  nothing was registered to run on its own: no scheduled task, nothing in Run. If you want it: ain auto setup"
    exit 0
} catch {
    Say-Pair "حصل خطأ مش متوقع: $($_.Exception.Message)" "Unexpected error: $($_.Exception.Message)" Red
    Restore-Old
    exit 1
} finally {
    if (Test-Path $stageDir) { try { Remove-Item -Recurse -Force $stageDir -ErrorAction SilentlyContinue } catch {} }
}
