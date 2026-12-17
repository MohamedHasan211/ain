param([switch]$Delete)
$ErrorActionPreference='Continue'
$sp=[IO.Path]::DirectorySeparatorChar
function Z($n){ if($n -ge 1GB){'{0:N1} GB' -f ($n/1GB)} elseif($n -ge 1MB){'{0:N1} MB' -f ($n/1MB)} elseif($n -ge 1KB){'{0:N0} KB' -f ($n/1KB)} else {"$n B"} }
function P($b,$r){ foreach($x in $r.Split('\')){ if($x){ $b=join-path $b $x } }; $b }
function F($x){ if(-not $x){return ''}; try{ [IO.Path]::GetFullPath($x) }catch{ '' } }
function N($c,$p){ if(-not $c -or -not $p){return $false}; $c=$c.TrimEnd('\','/').ToLower(); $p=$p.TrimEnd('\','/').ToLower(); ($c -eq $p) -or $c.StartsWith($p+$sp) }
function W($x){ $n=0; try{ gci -lit $x -Recurse -Force -File -ea 0 | % { $n+=$_.Length } }catch{}; $n }
$usr=$env:USERPROFILE; $loc=$env:LOCALAPPDATA; $roa=$env:APPDATA; $pub=$env:PUBLIC; $tmp=$env:TEMP
if(-not $usr -or -not $loc){ echo 'USERPROFILE or LOCALAPPDATA is not set. Nothing was done.'; return }
$kep=@(); foreach($x in @((P $usr '.ain'),(P $usr 'Rook'),(P $usr 'Rakza'),(P $usr '.config\Rook'),(P $roa 'Rook'),(P $roa 'Ain'),(P $loc 'Rook'))){ $y=F $x; if($y){ $kep+=$y } }
$rn='^(ain|rook)([ ._-].*)?$'
$rf='^(ain|rook)(-app|-setup)?-[0-9]+\.[0-9]+\.[0-9]+(-windows)?\.zip(\.sha256)?$|^(ain|rook)-update\.json$'
function Q($x){
 foreach($r in @('resources\app\engine\ain.py','engine\ain.py')){ if((test-path -lit (P $x $r)) -and (test-path -lit (P $x 'Ain.exe'))){ return 'Ain app folder (Ain.exe)' } }
 foreach($r in @('resources\app\core\rooklib.py','core\rooklib.py')){ if((test-path -lit (P $x $r)) -and (test-path -lit (P $x 'Rook.exe'))){ return 'Rook app folder (Rook.exe)' } }
 foreach($r in @('resources\app\package.json','app\package.json','package.json')){ $y=P $x $r; if(test-path -lit $y){ $nm=''; try{ $nm=[string](gc -lit $y -Raw -ea 1 | ConvertFrom-Json).name }catch{}; if($nm -match '^(ain|rook)$'){ return "!$nm app files (package.json name=$nm)" } } }
 ''
}
function G($root,$dep){ $out=@(); if(-not (test-path -lit $root)){ return $out }; foreach($kid in @(gci -lit $root -Directory -Force -ea 0)){ if($kid.Name -match $rn){ $out+=$kid.FullName } elseif($dep -gt 1 -and $kid.Name -notmatch '^(windows|\$recycle\.bin|system volume information|config\.msi|recovery|perflogs|node_modules|\.git)$'){ $out+=G $kid.FullName ($dep-1) } }; $out }
$rts=@(); foreach($x in @($env:ProgramFiles,${env:ProgramFiles(x86)},$loc,(P $loc 'Programs'),$roa,$usr,(P $usr 'Downloads'),(P $usr 'Desktop'),(P $usr 'Documents'),(P $usr 'OneDrive\Desktop'),(P $pub 'Desktop'))){ if($x -and (test-path -lit $x)){ $rts+=F $x } }
$rts=@($rts | select -Unique)
$cnd=@(); foreach($x in $rts){ $cnd+=@(G $x 2) }; if($tmp){ $cnd+=@(G $tmp 1) }
foreach($v in @([IO.DriveInfo]::GetDrives() | ? { $_.IsReady -and $_.DriveType -ne 'Network' } | % { $_.Name })){ $cnd+=@(G $v 2) }
$hit=@{}; $skp=@(); $seen=@{}
foreach($x in $cnd){
 $y=F $x; if(-not $y -or $seen[$y]){ continue }; $seen[$y]=1
 if(-not (test-path -lit $y)){ continue }
 $pro=$false; foreach($k in $kep){ if((N $y $k) -or (N $k $y)){ $pro=$true } }
 if($pro){ if($kep -notcontains $y){ $skp+=@{P=$y;R='inside a data folder'} }; continue }
 if($tmp -and (N $y (F $tmp)) -and ((split-path $y -Leaf) -match '^(ain|rook)-(install|dl|upd|swap)-')){ $hit[$y]='TEMP installer staging'; continue }
 if(test-path -lit $y -PathType Container){ $q=Q $y; if($q -and $q.StartsWith('!')){ $skp+=@{P=$y;R=($q.Substring(1)+' - no .exe - left alone (delete by hand if it is an old copy)')} } elseif($q){ $hit[$y]=$q } else { $skp+=@{P=$y;R='no program files inside'} } }
}
$fls=@(); foreach($x in $rts){ foreach($y in @(gci -lit $x -File -Force -ea 0)){ if($y.Name -match $rf){ $fls+=$y.FullName } } }
$fls=@($fls | select -Unique)
$mxv=@{}; foreach($y in $fls){ $nm=split-path $y -Leaf; $ap=($nm -split '[-_.]')[0].ToLower(); $vv=[version]'0.0.0'; if($nm -match '([0-9]+\.[0-9]+\.[0-9]+)'){ $vv=[version]$Matches[1] }; if(-not $mxv[$ap] -or $vv -gt $mxv[$ap]){ $mxv[$ap]=$vv } }
$fls=@($fls | ? { $nm=split-path $_ -Leaf; $ap=($nm -split '[-_.]')[0].ToLower(); $vv=[version]'0.0.0'; if($nm -match '([0-9]+\.[0-9]+\.[0-9]+)'){ $vv=[version]$Matches[1] }; $vv -ne $mxv[$ap] })
$run=@(); $rk='HKCU:\Software\Microsoft\Windows\CurrentVersion\Run'
if(test-path -lit $rk){ try{ foreach($pp in (Get-ItemProperty -lit $rk -ea 1).PSObject.Properties){ if($pp.Name -notlike 'PS*'){ foreach($k in $hit.Keys){ if(([string]$pp.Value) -like "*$k*"){ $run+=@{N=$pp.Name;V=[string]$pp.Value;P=$k} } } } } }catch{} }
$lnk=@(); $sh=$null; try{ $sh=New-Object -ComObject WScript.Shell }catch{}
foreach($x in @((P $usr 'Desktop'),(P $pub 'Desktop'),(P $roa 'Microsoft\Windows\Start Menu\Programs'))){ if(-not (test-path -lit $x)){ continue }; foreach($y in @(gci -lit $x -Recurse -Force -Filter *.lnk -ea 0)){ $tg=''; if($sh){ try{ $tg=[string]$sh.CreateShortcut($y.FullName).TargetPath }catch{} }; $wh=''; if($tg){ foreach($k in $hit.Keys){ if(N (F $tg) $k){ $wh="points at $tg" } } } elseif($y.Name -match '^(ain|rook)(\.exe)?\.lnk$'){ $wh='name match, target unreadable' }; if($wh){ $lnk+=@{P=$y.FullName;R=$wh} } } }
echo ''
if($Delete){ echo '=== Ain / Rook cleanup - DELETE MODE ===' } else { echo '=== Ain / Rook cleanup - DRY RUN, nothing deleted ===' }
$tot=0
echo ''
echo 'Program folders:'
$i=0; foreach($k in ($hit.Keys | Sort-Object)){ $i++; $z=W $k; $tot+=$z; echo ("  {0}. {1}  [{2}]  {3}" -f $i,$k,(Z $z),$hit[$k]) }
if($i -eq 0){ echo '  (none)' }
echo ''
echo 'Installer files:'
$i=0; foreach($y in ($fls | Sort-Object)){ $i++; $z=0; try{ $z=(Get-Item -lit $y -Force).Length }catch{}; $tot+=$z; echo ("  {0}. {1}  [{2}]" -f $i,$y,(Z $z)) }
if($i -eq 0){ echo '  (none)' }
echo ''
echo 'Login entries:'
$i=0; foreach($r in $run){ $i++; echo ("  {0}. {1} = {2}  (starts {3})" -f $i,$r.N,$r.V,$r.P) }
if($i -eq 0){ echo '  (none)' }
echo ''
echo 'Shortcuts:'
$i=0; foreach($r in $lnk){ $i++; echo ("  {0}. {1}  ({2})" -f $i,$r.P,$r.R) }
if($i -eq 0){ echo '  (none)' }
echo ''
echo 'KEPT - your data:'
foreach($k in $kep){ if(test-path -lit $k){ echo ("  [ok] {0}  [{1}]" -f $k,(Z (W $k))) } else { echo ("  [--] {0}  (absent)" -f $k) } }
if($skp.Count){ echo ''; echo 'Skipped:'; foreach($s in $skp){ echo ("  {0}  ({1})" -f $s.P,$s.R) } }
echo ''
if(-not $Delete){ echo ("TOTAL {0} in {1} folders and {2} files. Nothing deleted." -f (Z $tot),$hit.Count,$fls.Count); echo 'To delete, add -Delete at the end and run again.'; return }
$bad=0; $dn=0
$prc=@(Get-Process -ea 0 | ? { try{ $_.Path }catch{} })
echo 'Deleting:'
foreach($k in ($hit.Keys | Sort-Object)){
 $bz=''; foreach($pp in $prc){ if(N (F $pp.Path) $k){ $bz="$($pp.ProcessName) pid $($pp.Id)" } }
 if($bz){ echo ("  SKIPPED {0} - in use by {1}, close it first" -f $k,$bz); $bad++; continue }
 try{ ri -lit $k -Recurse -Force -Confirm:$false -ea 1; echo ("  removed {0}" -f $k); $dn++ }
 catch{ $lf=0
  foreach($y in @(gci -lit $k -Recurse -Force -File -ea 0)){ try{ [IO.File]::Delete($y.FullName) }catch{ $lf++; echo ("  kept (locked): {0}" -f $y.FullName) } }
  foreach($y in @(gci -lit $k -Recurse -Force -Directory -ea 0 | Sort-Object { $_.FullName.Length } -Descending)){ try{ [IO.Directory]::Delete($y.FullName) }catch{} }
  try{ [IO.Directory]::Delete($k); echo ("  removed {0}, except {1} locked" -f $k,$lf) }catch{ echo ("  PARTLY removed {0} - {1} locked, folder left" -f $k,$lf) }
  $bad++ }
}
foreach($y in ($fls | Sort-Object)){ try{ ri -lit $y -Force -Confirm:$false -ea 1; echo ("  removed {0}" -f $y) }catch{ echo ("  SKIPPED {0} - {1}" -f $y,$_.Exception.Message); $bad++ } }
foreach($r in $run){ try{ Remove-ItemProperty -lit $rk -Name $r.N -Confirm:$false -ea 1; echo ("  removed login entry {0}" -f $r.N) }catch{ echo ("  SKIPPED login entry {0} - {1}" -f $r.N,$_.Exception.Message); $bad++ } }
foreach($r in $lnk){ try{ ri -lit $r.P -Force -Confirm:$false -ea 1; echo ("  removed shortcut {0}" -f $r.P) }catch{ echo ("  SKIPPED shortcut {0} - {1}" -f $r.P,$_.Exception.Message); $bad++ } }
echo ''
echo ("Done: {0} folders removed, {1} problem(s) above. Your data folders were not touched." -f $dn,$bad)
