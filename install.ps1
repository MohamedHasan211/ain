# عين (ain) - تثبيت بسطر واحد.
# لازم يتحفظ UTF-8 بعلامة BOM: PowerShell 5.1 بيقرا الملف من غير BOM كـANSI،
# وبايتات العربي بتتحوّل لعلامات تنصيص، فالسكربت كله بيفشل في القراءة.
# السطر اللي بيتقال للناس، ونفسه في README:
#   $p = Join-Path $env:TEMP 'ain-install.ps1'; irm https://raw.githubusercontent.com/MohamedHasan211/ain/main/install.ps1 -OutFile $p; powershell -NoProfile -ExecutionPolicy Bypass -File $p
# ليه مش irm | iex: ده اللي وقع على أول جهاز ويندوز حقيقي. المحتوى بيرجع
# وعلامة BOM في أوله، و iex بيقراها جزء من أول سطر، فأول سطر (وهو تعليق)
# بيتنفّذ كأمر، و param ما بتبقاش أول حاجة في البلوك فبتتقرا كأنها أمر.
# الطريقة اللي فوق بتنزّل الملف زي ما هو وبتشغّله بـ -File: الملف بيتقرا
# بالـ BOM بتاعه زي أي سكربت، و param بتتبني صح. و -ExecutionPolicy Bypass
# على العملية اللي بتتشغّل دي بس، عشان جهاز فيه Restricted مايقفش.
param([string]$Commit = '', [switch]$Register)

$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}

# ------------------------------------------------------------------ language
# الإنستولر بيتكلم إنجليزي زي باقي الأداة. عربي بس لو AIN_LANG=ar.
$AIN_UI_LANG = $env:AIN_LANG
function Say-Pair {
    param([string]$En, [string]$Ar, [string]$Color = '')
    $text = $En
    if ($AIN_UI_LANG -eq 'ar') { $text = $Ar }
    if ($Color) { Write-Host $text -ForegroundColor $Color } else { Write-Host $text }
}

# ------------------------------------------------------------------ cache
# raw.githubusercontent.com بيخزّن النسخة ٥ دقايق (max-age=300). من غير كده،
# إعادة التثبيت بعد تعديل بترجّع النسخة القديمة وهي بتقول إنها نجحت.
# فبنسأل عن رقم آخر كوميت، وبنحطه في كل رابط — فاللي بيتنزّل هو آخر حاجة اتدفعت.
# الطريقة اللي بتشتغل: بنجيب رقم آخر كوميت، وبننزّل من مسار الكوميت نفسه
# (raw.githubusercontent.com/<المستخدم>/<الريبو>/<الكوميت>/<الملف>).
# المسار ده مختلف عن مسار main، فالـ CDN مش بيخدّم نسخة قديمة منه — وده اللي
# بيخلّي إعادة التثبيت تجيب آخر حاجة اتدفعت، مش نسخة مخزّنة من ٥ دقايق.
$stamp = ''
if ($Commit) {
    # مثبّت على كوميت بعينه (الاختبارات بتستخدم ده). بنتأكد إنه شكل كوميت قبل ما نستخدمه،
    # وإلا الرابط بيبقى أي نص وبننزّل 404 من غير ما نعرف ليه.
    if ($Commit -notmatch '^[0-9a-fA-F]{7,40}$') {
        Say-Pair "The commit to install is not a commit id: $Commit" "الكوميت اللي عايز تسطّبه مش رقم كوميت: $Commit" Red
        exit 2
    }
    $stamp = $Commit
}
try {
    if ($Commit) { throw 'pinned' }
    $head = Invoke-RestMethod -Uri 'https://api.github.com/repos/MohamedHasan211/ain/commits/main' `
                              -Headers @{ 'User-Agent' = 'ain-installer' } -UseBasicParsing -TimeoutSec 30
    if ($head.sha) { $stamp = $head.sha }
} catch { }

if ($stamp) {
    $refName = $stamp
    $base = "https://raw.githubusercontent.com/MohamedHasan211/ain/$stamp"
    $stampLabel = if ($stamp.Length -ge 12) { $stamp.Substring(0, 12) } else { $stamp }
} else {
    $refName = 'main'
    $base = 'https://raw.githubusercontent.com/MohamedHasan211/ain/main'
    $stampLabel = 'main (could not read the latest commit)'
}
$dir  = Join-Path $env:LOCALAPPDATA 'ain'
New-Item -ItemType Directory -Force -Path $dir | Out-Null

# ------------------------------------------------------------------ قايمة الملفات
# القايمة بتيجي من ain.files في الريبو نفسه: مصدر واحد للحقيقة، ومحتاجة الـAPI.
# لو مش راجعة، بنسأل الـAPI كخطة تانية.
$files = @()
try {
    $manifest = Invoke-WebRequest -Uri "$base/ain.files" -UseBasicParsing -TimeoutSec 30
    $files = @(($manifest.Content -split "`n") | ForEach-Object { $_.Trim() } | Where-Object { $_ })
} catch {
    $files = @()
}
if (-not $files -or $files.Count -lt 8) {
    try {
        $listing = Invoke-RestMethod -Uri "https://api.github.com/repos/MohamedHasan211/ain/contents?ref=$refName" `
                                     -Headers @{ 'User-Agent' = 'ain-installer' } -UseBasicParsing -TimeoutSec 30
        $files = @($listing | Where-Object {
            $_.type -eq 'file' -and ($_.name -like '*.py' -or $_.name -eq 'ain.cmd')
        } | ForEach-Object { $_.name })
        # الخطة التانية (الـAPI) مابترجّعش غير ملفات .py و ain.cmd، فملفات
        # البصمة والقايمة نفسها كانت بتغيب: النسخة المتسطّبة تبقى من غير
        # ain.hashes، وفحص الووكر مايلاقيش بصمة يتأكد منها. بنضيفهم هنا
        # عشان الطريقتين يوصلوا لنفس الملفات.
        if ($files) {
            foreach ($need in @('ain.files', 'ain.hashes')) {
                if ($files -notcontains $need) { $files += $need }
            }
        }
    } catch {
        $files = @()
    }
}
if (-not $files -or $files.Count -lt 8) {
    Say-Pair "Could not read the file list from GitHub, so nothing was installed. Check the connection and run the line again." "مقدرتش أقرا قايمة الملفات من GitHub، فمفيش حاجة اتسطبت. اتأكد من الاتصال وشغّل السطر تاني." Red
    exit 1
}

Say-Pair "ain: downloading files into $dir (commit $stampLabel)" "عين: بنزّل الملفات في $dir (كوميت $stampLabel)"
foreach ($f in $files) {
    try {
        # F29: بننزّل على .tmp وبعدين بننقل: انقطاع في النص مايسيبش ملف .py ناقص.
        $tmpFile = (Join-Path $dir $f) + '.tmp'
        Invoke-WebRequest -Uri "$base/$f" -OutFile $tmpFile -UseBasicParsing -TimeoutSec 60
        Move-Item -Force -Path $tmpFile -Destination (Join-Path $dir $f)
        Say-Pair "  got: $f" "  نزل: $f"
    } catch {
        Say-Pair "  download failed: $f - $($_.Exception.Message)" "  فشل تنزيل: $f — $($_.Exception.Message)" Red
        Write-Host ""
        Say-Pair "Install stopped: a missing file would leave a broken tool. Run the line again." "التثبيت وقف: مفيش ملف ناقص بيسيب أداة شغالة. جرّب السطر تاني." Red
        exit 1
    }
}

# الووكر بالرست (اختياري). لو مش موجود، ain بيمشي بمسار البايثون عادي.
try {
    $walker = Join-Path $dir 'ain_walk.exe'
    Invoke-WebRequest -Uri 'https://github.com/MohamedHasan211/ain/releases/download/walker-latest/ain_walk.exe' -OutFile $walker -UseBasicParsing -TimeoutSec 60
    # الملف ده مش من الكوميت، فمش بنشغّله غير لو بصمته مطابقة لبصمة منشورة في الريبو.
    $want = ''
    $hashes = Join-Path $dir 'ain.hashes'
    if (Test-Path $hashes) {
        foreach ($line in Get-Content $hashes) {
            $parts = $line -split '\s+'
            if ($parts.Count -ge 2 -and $parts[1] -eq 'ain_walk.exe') { $want = $parts[0] }
        }
    }
    $got = (Get-FileHash -Algorithm SHA256 -Path $walker).Hash.ToLower()
    if (-not $want) {
        # مفيش ain.hashes يعني مفيش بصمة منشورة أتأكد منها: الملف بيتشال.
        Remove-Item -Force $walker -ErrorAction SilentlyContinue
        Say-Pair "  No published hash for ain_walk.exe was found (ain.hashes is missing), so it was removed and will not be used." "  مفيش بصمة منشورة لـ ain_walk.exe (ملف ain.hashes مش موجود)، فاتشال ومش هيتستخدم." Yellow
    } elseif ($want -ne $got) {
        Remove-Item -Force $walker -ErrorAction SilentlyContinue
        Say-Pair "  ain_walk.exe did not match its published hash, so it was removed and will not be used." "  ain_walk.exe مش مطابق للبصمة المنشورة، فاتشال ومش هيتستخدم." Yellow
    } else {
        Say-Pair "  got: ain_walk.exe (hash verified; optional - ain index --walker)" "  نزل: ain_walk.exe (البصمة اتأكدت؛ اختياري — ain index --walker)"
    }
} catch {
    Say-Pair "  ain_walk.exe is not available right now. Not a problem: ain uses the Python walker." "  ain_walk.exe مش متاح دلوقت. مش مشكلة: ain بيمشي بمسار البايثون." Yellow
}

# ------------------------------------------------------------------ بايثون
$py = $null
foreach ($cand in @('py', 'python', 'python3')) {
    $cmd = Get-Command $cand -ErrorAction SilentlyContinue
    if ($cmd) { $py = $cmd.Source; break }
}
if (-not $py) {
    Say-Pair "No Python on this machine. Install it from python.org, tick Add python to PATH, then run this line again." "مفيش بايثون على الجهاز. نزّله من python.org وعَلّم على Add python to PATH، وبعدها شغّل السطر تاني." Yellow
    exit 1
}
$version = & $py -c "import sys; print('%d.%d' % sys.version_info[:2])"
Say-Pair "  python: $version ($py)" "  بايثون: $version ($py)"

# ------------------------------------------------------------------ PATH
$userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
if (-not $userPath) { $userPath = '' }
$segments = @($userPath -split ';' | Where-Object { $_ })
if (-not ($segments | Where-Object { $_.TrimEnd('\') -ieq $dir.TrimEnd('\') })) {
    $newPath = ($userPath.TrimEnd(';') + ';' + $dir).TrimStart(';')
    [Environment]::SetEnvironmentVariable('Path', $newPath, 'User')
    Say-Pair "  added to PATH: $dir" "  اتضاف للـ PATH: $dir"
} else {
    Say-Pair "  already on PATH: $dir" "  موجود في الـ PATH أصلاً: $dir"
}
$env:Path = $env:Path + ';' + $dir

# ------------------------------------------------------------------ تحقق حقيقي
# كل فحص بيتشغّل على النسخة المتسطّبة نفسها، من الفولدر اللي فيه الملفات.
# لو أي واحد فيهم فشل، التثبيت بيتقال إنه فشل — مفيش «اتثبت» وهو مش بيفتح.
if ($stamp) {
    try { Set-Content -Path (Join-Path $dir 'ain.commit') -Value $stamp -Encoding ascii -NoNewline } catch {}
}
$entry = Join-Path $dir 'ain.py'
$failed = @()

function Check-Ain {
    param([string]$Label, [string[]]$Args)
    # F25: تحت ErrorActionPreference='Stop' أي سطر على stderr من العملية الابنة
    # بيتحوّل لخطأ قاتل، فالتثبيت كان بيفشل على تحذير. هنا بنخفّضها حوالين النداء.
    $old = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    try {
        $out = & $py $entry @Args 2>&1
        $code = $LASTEXITCODE
    } finally {
        $ErrorActionPreference = $old
    }
    if ($code -ne 0) {
        $script:failed += "$Label (exit $code)"
        Say-Pair "  FAILED: $Label" "  فشل: $Label" Red
        foreach ($line in @($out | Select-Object -Last 6)) { Write-Host "    $line" -ForegroundColor DarkGray }
        return $false
    }
    Say-Pair "  ok: $Label" "  تمام: $Label"
    return $true
}

Write-Host ""
Say-Pair "Checking that the installed copy actually runs:" "بنتأكد إن النسخة المتسطّبة بتشتغل فعلًا:"
Check-Ain 'ain doctor (all modules)' @('doctor') | Out-Null
Check-Ain 'ain --version' @('--version') | Out-Null
$installed = (& $py $entry --version 2>&1) -join ' '
Say-Pair "  installed: $installed   (repo commit $stampLabel)" "  اللي اتسطّب: $installed   (كوميت $stampLabel)"
if ($stamp) {
    Say-Pair "  every file came from commit $stamp" "  كل ملف جه من الكوميت $stamp"
}
Check-Ain 'ain health' @('health') | Out-Null
Check-Ain 'ain goal list' @('goal', 'list') | Out-Null
Check-Ain 'ain skills list' @('skills', 'list') | Out-Null
# الاتنين دول بالـ --help: ui windows بيرجع بكود غير صفر لو مفيش نوافذ،
# وlive stop بيقفل العملية الشغالة — مش شغل التثبيت.
Check-Ain 'ain ui windows --help' @('ui', 'windows', '--help') | Out-Null
Check-Ain 'ain live stop --help' @('live', 'stop', '--help') | Out-Null

if ($failed.Count -gt 0) {
    Write-Host ""
    Say-Pair "Install is NOT complete. These do not run on the installed copy:" "التثبيت مش مكتمل. الحاجات دي مش بتشتغل على النسخة المتسطّبة:" Red
    foreach ($f in $failed) { Write-Host "  - $f" -ForegroundColor Red }
    Say-Pair "Nothing was registered to run on its own. Run the line again; if it repeats, send the lines above." "مفيش حاجة اتسجلت تشتغل لوحدها. شغّل السطر تاني، ولو كرر ابعت السطور اللي فوق." Red
    exit 1
}

# ------------------------------------------------------------------ تشغيل من نسخة cmd جديدة
Write-Host ""
Say-Pair "Checking that the ain command works from a fresh shell:" "بنتأكد إن أمر ain نفسه شغال من جلسة جديدة:"
& cmd /c "ain --version"
if ($LASTEXITCODE -ne 0) {
    Say-Pair "The command does not run in this session. Close the window, open a new one, then type: ain status" "الأمر مش شغال في الجلسة دي. اقفل النافذة وافتح واحدة جديدة، وبعدها اكتب: ain status" Yellow
    exit 1
}

# الجولة التلقائية والعملية اللي بتفضل شغالة: دول بيسجّلوا حاجات بتشتغل لوحدها
# على الجهاز — مهمة مجدولة، ومفتاح في Run — فمش بنعملهم من غير ما تقول.
# F30: قبل كده كانوا بيتسجلوا على طول. دلوقتي بيقولك الأمرين، والتنفيذ بـ-Register.
Write-Host ""
if ($Register) {
    Say-Pair "Registering the automatic round (runs on its own three times a day):" "بنسجّل الجولة التلقائية (بتشتغل لوحدها ٣ مرات في اليوم):"
    & cmd /c "ain auto setup"
    if ($LASTEXITCODE -ne 0) {
        Say-Pair "  Not registered. You can do it later with: ain auto setup" "  التسجيل مش مكتمل. تقدر تجربه بعدين بـ: ain auto setup" Yellow
    }
    Write-Host ""
    Say-Pair "Registering ain to start with Windows and stay on while the machine is on:" "بنسجّل عين إنه يقوم مع الويندوز ويشتغل طول ما الجهاز مفتوح:"
    & cmd /c "ain live install"
    if ($LASTEXITCODE -ne 0) {
        Say-Pair "  Not done. You can do it later with: ain live install" "  مش مكتمل. تقدر تجربه بعدين بـ: ain live install" Yellow
    }
} else {
    Say-Pair "Nothing was registered to run on its own: no scheduled task, and nothing added to your Run key." "مفيش حاجة اتسجلت تشتغل لوحدها: مفيش مهمة مجدولة، ومفيش حاجة اتضافت لـ Run."
    Say-Pair "  If you want the automatic round, type: ain auto setup" "  لو عايز الجولة التلقائية اكتب: ain auto setup"
    Say-Pair "  Without it: nothing is learned or watched on its own." "  من غيره: مفيش تعلّم ولا مراقبة بتحصل لوحدها."
    Say-Pair "  If you want the live log, type: ain live install" "  لو عايز اللوج الحيّ اكتب: ain live install"
    Say-Pair "  Without it: nothing is recorded while you work." "  من غيره: مفيش حاجة بتتسجل وإنت شغال."
}

# ------------------------------------------------------------------ shortcut
# اختصار على الديسكتوب بيفتح النافذة. لو فشل، التثبيت مش بيفشل عشانه.
try {
    $desktop = [Environment]::GetFolderPath('Desktop')
    $lnk = Join-Path $desktop 'ain.lnk'
    $shell = New-Object -ComObject WScript.Shell
    $sc = $shell.CreateShortcut($lnk)
    $sc.TargetPath = Join-Path $dir 'ain.cmd'
    $sc.Arguments = 'win'
    $sc.WorkingDirectory = $dir
    $sc.WindowStyle = 1
    $sc.Description = 'ain - type what you want'
    $sc.Save()
    Say-Pair "  desktop shortcut: $lnk  (opens the ain window)" "  اختصار على الديسكتوب: $lnk  (بيفتح نافذة ain)"
} catch {
    Say-Pair "  Shortcut not created. You can open the window with: ain win" "  الاختصار مش اتعمل. تقدر تفتح النافذة بـ: ain win" Yellow
}

Write-Host ""
Say-Pair "ain is installed, and the installed copy was checked and runs. Open a NEW window, and a normal one (not Administrator), so PATH is re-read, then type:" "عين اتثبت، والنسخة المتسطّبة اتفحصت وبتشتغل. افتح نافذة جديدة عادية (مش Administrator) عشان الـ PATH يتقرا من جديد، وبعدها اكتب:"
Write-Host "  ain index" -ForegroundColor Cyan
if ($AIN_UI_LANG -eq 'ar') {
    Write-Host '  ain auto watch "$env:USERPROFILE\Downloads"   (الفولدر اللي عايزه يراقبه)' -ForegroundColor Cyan
} else {
    Write-Host '  ain auto watch "$env:USERPROFILE\Downloads"   (the folder to watch)' -ForegroundColor Cyan
}
Say-Pair "  ain auto today     (what it did on its own today)" "  ain auto today     (اللي عمله النهاردة لوحده)" Cyan
Say-Pair "  ain live setup     (downloads whisper so it can hear speech)" "  ain live setup     (ينزّل whisper عشان يسمع الكلام)" Cyan
Say-Pair "  ain live day 16:00 (what it was doing at 4pm)" "  ain live day 16:00 (كنت بعمل ايه الساعة ٤)" Cyan
Say-Pair "  ain live stop      (stop it - one command)" "  ain live stop      (يقفله — أمر واحد)"
Say-Pair "  ain auto remove    (if you want to stop the automatic round)" "  ain auto remove    (لو عايز توقف الجولة التلقائية)"
Write-Host ""
Say-Pair "All its data is in: $env:USERPROFILE\.ain  (delete that folder and it is gone)" "بياناته كلها في: $env:USERPROFILE\.ain  (امسح الفولدر ده وبس، وخلاص)"
Say-Pair "It does not delete any file and does not change any file's content. Organize stops before moving anything unless you add --yes, and every move has a log that undoes it." "وهو مابيمسحش أي ملف، ومابيعدلش محتوى أي ملف. الترتيب (ain do organize) بيوقف قبل ما يحرّك أي حاجة إلا لو زوّدت --yes، وكل حركة ليها لوج بترجّعها."
