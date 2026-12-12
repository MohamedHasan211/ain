# عين (ain) - تثبيت بسطر واحد.
#   irm https://raw.githubusercontent.com/MohamedHasan211/ain/main/install.ps1 | iex
$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}

$base = 'https://raw.githubusercontent.com/MohamedHasan211/ain/main'
$dir  = Join-Path $env:LOCALAPPDATA 'ain'
New-Item -ItemType Directory -Force -Path $dir | Out-Null

# ------------------------------------------------------------------ قايمة الملفات
# بنجيب القايمة من الريبو نفسه، مش من قايمة مكتوبة بإيد هنا.
# السبب: القايمة المكتوبة بإيد بتنسى ملف جديد، والأداة بتبقى مكسورة من أول لحظة.
$files = @()
try {
    $listing = Invoke-RestMethod -Uri 'https://api.github.com/repos/MohamedHasan211/ain/contents?ref=main' `
                                 -Headers @{ 'User-Agent' = 'ain-installer' } -UseBasicParsing -TimeoutSec 30
    $files = @($listing | Where-Object {
        $_.type -eq 'file' -and ($_.name -like '*.py' -or $_.name -eq 'ain.cmd')
    } | ForEach-Object { $_.name })
} catch {
    $files = @()
}

if (-not $files -or $files.Count -lt 8) {
    Write-Host "  قايمة الملفات من GitHub مش راجعة، بمشي بقايمة محفوظة." -ForegroundColor Yellow
    $files = @(
        'ain.py', 'ain_core.py', 'ain_io.py', 'ain_mem.py', 'ain_fetch.py', 'ain_brain.py', 'ain_pack.py',
        'ain_learn.py', 'ain_do.py', 'ain_walk.py', 'ain_vec.py', 'ain_auto.py', 'ain_live.py',
        'ain_goal.py', 'ain_health.py', 'ain_apps.py', 'ain_ui.py', 'ain_resolve.py',
        'ain_skill.py', 'ain_win.py', 'ain_help_en.py', 'ain.cmd'
    )
}

Write-Host "عين: بنزّل الملفات في $dir"
foreach ($f in $files) {
    try {
        Invoke-WebRequest -Uri "$base/$f" -OutFile (Join-Path $dir $f) -UseBasicParsing -TimeoutSec 60
        Write-Host "  نزل: $f"
    } catch {
        Write-Host "  فشل تنزيل: $f — $($_.Exception.Message)" -ForegroundColor Red
        Write-Host ""
        Write-Host "التثبيت وقف: مفيش ملف ناقص بيسيب أداة شغالة. جرّب السطر تاني." -ForegroundColor Red
        exit 1
    }
}

# الووكر بالرست (اختياري). لو مش موجود، ain بيمشي بمسار البايثون عادي.
try {
    Invoke-WebRequest -Uri 'https://github.com/MohamedHasan211/ain/releases/download/walker-latest/ain_walk.exe' -OutFile (Join-Path $dir 'ain_walk.exe') -UseBasicParsing -TimeoutSec 60
    Write-Host "  نزل: ain_walk.exe (اختياري — ain index --walker، وقارن بـ ain bench)"
} catch {
    Write-Host "  ain_walk.exe مش متاح دلوقت. مش مشكلة: ain بيمشي بمسار البايثون." -ForegroundColor Yellow
}

# ------------------------------------------------------------------ بايثون
$py = $null
foreach ($cand in @('py', 'python', 'python3')) {
    $cmd = Get-Command $cand -ErrorAction SilentlyContinue
    if ($cmd) { $py = $cmd.Source; break }
}
if (-not $py) {
    Write-Host "مفيش بايثون على الجهاز. نزّله من python.org وعَلّم على Add python to PATH، وبعدها شغّل السطر تاني." -ForegroundColor Yellow
    exit 1
}
$version = & $py -c "import sys; print('%d.%d' % sys.version_info[:2])"
Write-Host "  بايثون: $version ($py)"

# ------------------------------------------------------------------ PATH
$userPath = [Environment]::GetEnvironmentVariable('Path', 'User')
if (-not $userPath) { $userPath = '' }
if ($userPath -notlike "*$dir*") {
    $newPath = ($userPath.TrimEnd(';') + ';' + $dir).TrimStart(';')
    [Environment]::SetEnvironmentVariable('Path', $newPath, 'User')
    Write-Host "  اتضاف للـ PATH: $dir"
} else {
    Write-Host "  موجود في الـ PATH أصلاً: $dir"
}
$env:Path = $env:Path + ';' + $dir

# ------------------------------------------------------------------ تحقق حقيقي
# كل فحص بيتشغّل على النسخة المتسطّبة نفسها، من الفولدر اللي فيه الملفات.
# لو أي واحد فيهم فشل، التثبيت بيتقال إنه فشل — مفيش «اتثبت» وهو مش بيفتح.
$entry = Join-Path $dir 'ain.py'
$failed = @()

function Check-Ain {
    param([string]$Label, [string[]]$Args)
    $out = & $py $entry @Args 2>&1
    $code = $LASTEXITCODE
    if ($code -ne 0) {
        $script:failed += "$Label (كود $code)"
        Write-Host "  فشل: $Label" -ForegroundColor Red
        foreach ($line in @($out | Select-Object -Last 6)) { Write-Host "    $line" -ForegroundColor DarkGray }
        return $false
    }
    Write-Host "  تمام: $Label"
    return $true
}

Write-Host ""
Write-Host "بنتأكد إن النسخة المتسطّبة بتشتغل فعلًا:"
Check-Ain 'ain doctor (كل الوحدات)' @('doctor') | Out-Null
Check-Ain 'ain --version' @('--version') | Out-Null
Check-Ain 'ain health' @('health') | Out-Null
Check-Ain 'ain goal list' @('goal', 'list') | Out-Null
Check-Ain 'ain skills list' @('skills', 'list') | Out-Null
# الاتنين دول بالـ --help: ui windows بيرجع بكود غير صفر لو مفيش نوافذ،
# وlive stop بيقفل العملية الشغالة — مش شغل التثبيت.
Check-Ain 'ain ui windows --help' @('ui', 'windows', '--help') | Out-Null
Check-Ain 'ain live stop --help' @('live', 'stop', '--help') | Out-Null

if ($failed.Count -gt 0) {
    Write-Host ""
    Write-Host "التثبيت مش مكتمل. الحاجات دي مش بتشتغل على النسخة المتسطّبة:" -ForegroundColor Red
    foreach ($f in $failed) { Write-Host "  - $f" -ForegroundColor Red }
    Write-Host "مفيش حاجة اتسجلت تشتغل لوحدها. شغّل السطر تاني، ولو كرر ابعت السطور اللي فوق." -ForegroundColor Red
    exit 1
}

# ------------------------------------------------------------------ تشغيل من نسخة cmd جديدة
Write-Host ""
Write-Host "بنتأكد إن أمر ain نفسه شغال من جلسة جديدة:"
& cmd /c "ain --version"
if ($LASTEXITCODE -ne 0) {
    Write-Host "الأمر مش شغال في الجلسة دي. اقفل النافذة وافتح واحدة جديدة، وبعدها اكتب: ain status" -ForegroundColor Yellow
    exit 1
}

# الجولة التلقائية: مهمة ويندوز مجدولة ٣ مرات في اليوم، من غير أي باسورد محفوظ.
Write-Host ""
Write-Host "بنسجّل الجولة التلقائية (بتشتغل لوحدها ٣ مرات في اليوم):"
& cmd /c "ain auto setup"
if ($LASTEXITCODE -ne 0) {
    Write-Host "  التسجيل مش مكتمل. تقدر تجربه بعدين بـ: ain auto setup" -ForegroundColor Yellow
}

# العملية اللي بتفضل شغالة: تتسجل في Run بتاع المستخدم (من غير صلاحيات ولا باسورد).
Write-Host ""
Write-Host "بنسجّل عين إنه يقوم مع الويندوز ويشتغل طول ما الجهاز مفتوح:"
& cmd /c "ain live install"
if ($LASTEXITCODE -ne 0) {
    Write-Host "  مش مكتمل. تقدر تجربه بعدين بـ: ain live install" -ForegroundColor Yellow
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
    Write-Host "  اختصار على الديسكتوب: $lnk  (بيفتح نافذة ain)"
} catch {
    Write-Host "  الاختصار مش اتعمل. تقدر تفتح النافذة بـ: ain win" -ForegroundColor Yellow
}

Write-Host ""
Write-Host "عين اتثبت، والنسخة المتسطّبة اتفحصت وبتشتغل. افتح نافذة جديدة (مهم، عشان الـ PATH يتقرا من جديد) واكتب:"
Write-Host "  ain index" -ForegroundColor Cyan
Write-Host '  ain auto watch "$env:USERPROFILE\Downloads"   (الفولدر اللي عايزه يراقبه)' -ForegroundColor Cyan
Write-Host "  ain auto today     (اللي عمله النهاردة لوحده)" -ForegroundColor Cyan
Write-Host "  ain live setup     (ينزّل whisper عشان يسمع الكلام)" -ForegroundColor Cyan
Write-Host "  ain live day 16:00 (كنت بعمل ايه الساعة ٤)" -ForegroundColor Cyan
Write-Host "  ain live stop      (يقفله — أمر واحد)"
Write-Host "  ain auto remove    (لو عايز توقف الجولة التلقائية)"
Write-Host ""
Write-Host "بياناته كلها في: $env:USERPROFILE\.ain  (امسح الفولدر ده وبس، وخلاص)"
Write-Host "وهو مابيمسحش أي ملف، ومابيعدلش محتوى أي ملف. الترتيب (ain do organize) بيوقف قبل ما يحرّك أي حاجة إلا لو زوّدت --yes، وكل حركة ليها لوج بترجّعها."
