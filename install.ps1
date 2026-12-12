# عين (ain) - تثبيت بسطر واحد.
#   irm https://raw.githubusercontent.com/MohamedHasan211/ain/main/install.ps1 | iex
$ErrorActionPreference = 'Stop'
try { [Console]::OutputEncoding = [Text.Encoding]::UTF8 } catch {}

$base = 'https://raw.githubusercontent.com/MohamedHasan211/ain/main'
$dir  = Join-Path $env:LOCALAPPDATA 'ain'
New-Item -ItemType Directory -Force -Path $dir | Out-Null

Write-Host "عين: بنزّل الملفات في $dir"
foreach ($f in @('ain.py', 'ain_core.py', 'ain_mem.py', 'ain_brain.py', 'ain_pack.py', 'ain_learn.py', 'ain_do.py', 'ain_vec.py', 'ain_auto.py', 'ain.cmd')) {
    Invoke-WebRequest -Uri "$base/$f" -OutFile (Join-Path $dir $f) -UseBasicParsing
    Write-Host "  نزل: $f"
}

# الووكر بالرست (اختياري). لو مش موجود، ain بيمشي بمسار البايثون عادي.
try {
    Invoke-WebRequest -Uri 'https://github.com/MohamedHasan211/ain/releases/download/walker-latest/ain_walk.exe' -OutFile (Join-Path $dir 'ain_walk.exe') -UseBasicParsing
    Write-Host "  نزل: ain_walk.exe (اختياري — ain index --walker، وقارن بـ ain bench)"
} catch {
    Write-Host "  ain_walk.exe مش متاح دلوقت. مش مشكلة: ain بيمشي بمسار البايثون." -ForegroundColor Yellow
}

# بايثون موجود؟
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

# ضيف الفولدر للـ PATH بتاع المستخدم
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

# تحقق حقيقي: شغّل الأمر من نسخة cmd جديدة
Write-Host ""
Write-Host "بنتأكد إن الأمر شغال:"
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

Write-Host ""
Write-Host "عين اتثبت. افتح نافذة جديدة (مهم، عشان الـ PATH يتقرا من جديد) واكتب:"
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
