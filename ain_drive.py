#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Ain - driving programs on this machine.

This module opens a program, finds the window it actually produced, reads what
is on it, presses its controls and types into it - and then reads the result
back so the app can show what happened instead of claiming it.

Everything is built on Windows' own accessibility interface (UI Automation),
which is part of the operating system: no extra package, no licence, nothing to
install. The work happens in one PowerShell script that takes a JSON request and
returns a JSON answer, so the engine and the screen deal in data rather than in
scraped text.

Honesty rules baked in here:
  * "opened" means a real window was found, with its title, process and handle.
  * "typed" means the value was read back from the control afterwards.
  * when the machine cannot do something (no accessibility, no such window, a
    control that will not take input) the answer says which, and why.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile

IS_WINDOWS = os.name == "nt"

# The script below is the whole Windows side. It reads AIN_DRIVE_REQ (JSON),
# writes one JSON object to stdout, and never throws without saying why.
PS_DRIVER = r"""
$ErrorActionPreference = 'Stop'
try {
  Add-Type -AssemblyName UIAutomationClient, UIAutomationTypes, System.Windows.Forms
} catch {
  '{"ok":false,"code":"NO_UIA","why":"Windows accessibility is not available here: ' + ($_.Exception.Message -replace '"','') + '"}'
  exit 0
}

Add-Type @"
using System;
using System.Runtime.InteropServices;
public class AinDriveMouse {
  [DllImport("user32.dll")] public static extern bool SetCursorPos(int x, int y);
  [DllImport("user32.dll")] public static extern void mouse_event(uint f, uint dx, uint dy, uint d, UIntPtr e);
  [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
  [DllImport("user32.dll")] public static extern IntPtr GetForegroundWindow();
  public const uint LDOWN = 0x0002, LUP = 0x0004;
  public static void Click(int x, int y) {
    SetCursorPos(x, y); System.Threading.Thread.Sleep(120);
    mouse_event(LDOWN, 0, 0, 0, UIntPtr.Zero); System.Threading.Thread.Sleep(60);
    mouse_event(LUP, 0, 0, 0, UIntPtr.Zero);
  }
}
"@

$AE = [System.Windows.Automation.AutomationElement]
$TS = [System.Windows.Automation.TreeScope]
$CT = [System.Windows.Automation.ControlType]
$req = $env:AIN_DRIVE_REQ | ConvertFrom-Json

function Out($obj) { $obj | ConvertTo-Json -Compress -Depth 8 }

function ProcName($procId) {
  try { return (Get-Process -Id $procId -ErrorAction Stop).ProcessName } catch { return '' }
}

function Rect($el) {
  try {
    $r = $el.Current.BoundingRectangle
    return @{ x = [int]$r.X; y = [int]$r.Y; w = [int]$r.Width; h = [int]$r.Height }
  } catch { return @{ x = 0; y = 0; w = 0; h = 0 } }
}

function Describe($el) {
  if (-not $el) { return $null }
  $c = $el.Current
  return @{
    title = $c.Name
    type = $c.ControlType.ProgrammaticName -replace 'ControlType\.',''
    automationId = $c.AutomationId
    className = $c.ClassName
    handle = [long]$c.NativeWindowHandle
    pid = $c.ProcessId
    process = (ProcName $c.ProcessId)
    enabled = $c.IsEnabled
    hasFocus = $c.HasKeyboardFocus
    rect = (Rect $el)
  }
}

function TopWindows() {
  return $AE::RootElement.FindAll($TS::Children,
    (New-Object System.Windows.Automation.PropertyCondition($AE::ControlTypeProperty, $CT::Window)))
}

function VisibleWindows() {
  $out = @()
  foreach ($w in (TopWindows)) {
    try {
      $c = $w.Current
      if (-not $c.Name) { continue }
      if ($c.IsOffscreen) { continue }
      $out += (Describe $w)
    } catch {}
  }
  return $out
}

function MatchWindow($title, $procId, $handle) {
  # A caller that already knows which window it means - the one an open just
  # returned - says so with its handle, and that is used directly. No guessing
  # between two windows that look alike.
  foreach ($w in (TopWindows)) {
    try {
      $c = $w.Current
      if ($handle) {
        if ([long]$c.NativeWindowHandle -eq [long]$handle) { return $w }
        continue
      }
      if ($procId) {
        if ([int]$c.ProcessId -eq [int]$procId) { return $w }
        continue
      }
      if ($title -and $c.Name -and $c.Name.ToLower().Contains($title.ToLower())) { return $w }
    } catch {}
  }
  return $null
}

function FindControl($root, $name, $automationId) {
  $all = $root.FindAll($TS::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
  $contains = $null
  foreach ($el in $all) {
    try {
      $c = $el.Current
      if ($automationId -and $c.AutomationId -eq $automationId) { return $el }
      if ($name) {
        if ($c.Name -eq $name) { return $el }
        if (-not $contains -and $c.Name -and $c.Name.ToLower().Contains($name.ToLower())) { $contains = $el }
      }
    } catch {}
  }
  return $contains
}

function FocusedControl($win) {
  try {
    $cond = New-Object System.Windows.Automation.PropertyCondition($AE::HasKeyboardFocusProperty, $true)
    return $win.FindFirst($TS::Descendants, $cond)
  } catch { return $null }
}

function EditCapable($win) {
  # The controls that can hold text. Notepad on Windows 11 is not the old plain
  # Edit control any more, so both the Edit and the Document kinds count.
  $out = @()
  try {
    $all = $win.FindAll($TS::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
    foreach ($el in $all) {
      try {
        $t = $el.Current.ControlType.ProgrammaticName
        if ($t -eq 'ControlType.Edit' -or $t -eq 'ControlType.Document') { $out += $el }
      } catch {}
    }
  } catch {}
  return $out
}

function ResolveTextControl($win) {
  # Which control should the text go to? The one with the focus if there is
  # one, otherwise the only text control in the window. More than one and it is
  # refused: picking between them would be a guess.
  $f = FocusedControl $win
  if ($f) { return @{ ok = $true; el = $f; reason = 'the control with the keyboard focus' } }
  $edits = @(EditCapable $win)
  if ($edits.Count -eq 1) { return @{ ok = $true; el = $edits[0]; reason = 'the only text control in the window' } }
  if ($edits.Count -gt 1) {
    return @{ ok = $false; code = 'AMBIGUOUS_CONTROL'
              why = "$($edits.Count) text controls in that window; name the one you mean"
              candidates = @($edits | ForEach-Object { Describe $_ }) }
  }
  return @{ ok = $false; code = 'NO_CONTROL'
            why = 'the window has no text control and nothing in it has the keyboard focus' }
}

function ReadValue($el) {
  try {
    $p = $el.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern)
    return $p.Current.Value
  } catch {}
  try {
    $p = $el.GetCurrentPattern([System.Windows.Automation.TextPattern]::Pattern)
    return $p.DocumentRange.GetText(-1)
  } catch {}
  try { return $el.Current.Name } catch {}
  return $null
}

function FocusWindow($win) {
  try { [AinDriveMouse]::SetForegroundWindow([IntPtr]$win.Current.NativeWindowHandle) | Out-Null } catch {}
  try { $win.SetFocus() } catch {}
  Start-Sleep -Milliseconds 150
}

function PressControl($el) {
  foreach ($kind in @('InvokePattern','SelectionItemPattern','TogglePattern','ExpandCollapsePattern')) {
    try {
      $t = [System.Windows.Automation.InvokePattern]
      if ($kind -eq 'SelectionItemPattern') { $t = [System.Windows.Automation.SelectionItemPattern] }
      if ($kind -eq 'TogglePattern') { $t = [System.Windows.Automation.TogglePattern] }
      if ($kind -eq 'ExpandCollapsePattern') { $t = [System.Windows.Automation.ExpandCollapsePattern] }
      $p = $el.GetCurrentPattern($t.Pattern)
      switch ($kind) {
        'InvokePattern' { $p.Invoke() }
        'SelectionItemPattern' { $p.Select() }
        'TogglePattern' { $p.Toggle() }
        'ExpandCollapsePattern' { $p.Expand() }
      }
      return $kind
    } catch {}
  }
  $r = Rect $el
  if ($r.w -gt 0 -and $r.h -gt 0) {
    [AinDriveMouse]::Click([int]($r.x + $r.w / 2), [int]($r.y + $r.h / 2))
    return 'mouse'
  }
  return 'none'
}

function SendText($text) {
  # SendKeys treats these as commands; each is wrapped so the literal
  # character lands instead of being interpreted.
  $escaped = ''
  foreach ($ch in $text.ToCharArray()) {
    if ('+^%~(){}[]'.Contains([string]$ch)) { $escaped += '{' + $ch + '}' }
    elseif ($ch -eq "`n") { $escaped += '{ENTER}' }
    elseif ($ch -eq "`t") { $escaped += '{TAB}' }
    else { $escaped += [string]$ch }
  }
  [System.Windows.Forms.SendKeys]::SendWait($escaped)
}

$op = $req.op
$answer = @{ ok = $false; code = 'UNKNOWN_OP'; why = "no such operation: $op" }

try {
  switch ($op) {
    'windows' {
      $answer = @{ ok = $true; windows = (VisibleWindows) }
    }
    'open' {
      $before = @{}
      foreach ($w in (TopWindows)) { try { $before[[string]$w.Current.NativeWindowHandle] = $true } catch {} }
      $proc = $null
      try {
        if ($req.path) { $proc = Start-Process -FilePath $req.path -PassThru }
        else { $proc = Start-Process -FilePath $req.target -PassThru }
      } catch {
        $answer = @{ ok = $false; code = 'LAUNCH_FAILED'; why = ($_.Exception.Message -replace '"','') }
        break
      }
      $startedPid = 0
      $startedName = ''
      if ($proc) { $startedPid = [int]$proc.Id; $startedName = (ProcName $startedPid) }
      $deadline = (Get-Date).AddSeconds([double]$req.timeout)
      $found = $null
      $how = ''
      # A program can hand its window to another process - a packaged app opens
      # through ApplicationFrameHost, a launcher exits and something else draws.
      # So the window is matched three ways, in order: the process we started,
      # another process with the same name, and finally any window that was not
      # open before the launch.
      while ((Get-Date) -lt $deadline -and -not $found) {
        Start-Sleep -Milliseconds 300
        foreach ($w in (TopWindows)) {
          try {
            $c = $w.Current
            if (-not $c.Name) { continue }
            if ($req.title -and -not $c.Name.ToLower().Contains(([string]$req.title).ToLower())) { continue }
            # One rule: the window must belong to the process this run started.
            # Widening it would mean guessing between windows that look alike,
            # which is what the refusals exist to prevent. When that process
            # owns no window, the answer says which process owns the one that
            # appeared - a fact, not a licence to use it.
            if ($startedPid -and [int]$c.ProcessId -eq $startedPid) { $found = $w; $how = 'pid'; break }
          } catch {}
        }
      }
      if ($found) {
        $answer = @{ ok = $true; window = (Describe $found); matched = $how;
                     started_pid = $startedPid; started_process = $startedName }
      } else {
        $alive = $false
        if ($startedPid) { try { $alive = -not (Get-Process -Id $startedPid -ErrorAction Stop).HasExited } catch { $alive = $false } }
        # Who owns the window that did appear? On Windows 11 the console runs
        # inside Windows Terminal, so the window belongs to WindowsTerminal.exe
        # while the process we started owns none. Saying that is useful; using
        # that window anyway would be guessing, so it is reported, not used.
        $host = $null
        foreach ($w in (TopWindows)) {
          try {
            $c = $w.Current
            if (-not $c.Name) { continue }
            $name = (ProcName $c.ProcessId)
            $isNew = -not $before.ContainsKey([string]$c.NativeWindowHandle)
            $isHost = $name -match '^(WindowsTerminal|conhost|OpenConsole)$'
            if ($isNew -or $isHost) {
              $host = @{ title = $c.Name; pid = $c.ProcessId; process = $name
                         handle = [long]$c.NativeWindowHandle; appeared_after_launch = $isNew }
              break
            }
          } catch {}
        }
        $note = ''
        if ($host) {
          $note = "the process started no window of its own; the window that appeared belongs to " +
                  "$($host.process) (pid $($host.pid)), which hosts it"
        }
        $answer = @{
          ok = $false
          code = 'NO_WINDOW'
          why = "the process started, but it owns no window within $($req.timeout)s"
          note = $note
          host_window = $host
          started_pid = $startedPid
          started_process = $startedName
          started_alive = $alive
          looked_for = "a window owned by pid $startedPid, the process this run started"
          windows_seen = (VisibleWindows)
        }
      }
    }
    'tree' {
      $win = MatchWindow $req.title $req.pid $req.handle
      if (-not $win) { $answer = @{ ok = $false; code = 'NO_WINDOW'; why = "no window matching '$($req.title)' is open" }; break }
      $max = [int]$req.depth
      $nodes = @()
      $all = $win.FindAll($TS::Descendants, [System.Windows.Automation.Condition]::TrueCondition)
      foreach ($el in $all) {
        if ($nodes.Count -ge 400) { break }
        try {
          $c = $el.Current
          $nodes += @{
            type = ($c.ControlType.ProgrammaticName -replace 'ControlType\.','')
            name = $c.Name
            automationId = $c.AutomationId
            className = $c.ClassName
            enabled = $c.IsEnabled
            value = (ReadValue $el)
            rect = (Rect $el)
          }
        } catch {}
      }
      $answer = @{ ok = $true; window = (Describe $win); nodes = $nodes; count = $nodes.Count }
    }
    'click' {
      $win = MatchWindow $req.title $req.pid $req.handle
      if (-not $win) { $answer = @{ ok = $false; code = 'NO_WINDOW'; why = "no window matching '$($req.title)' is open" }; break }
      FocusWindow $win
      $el = FindControl $win $req.name $req.automationId
      if (-not $el) { $answer = @{ ok = $false; code = 'NO_CONTROL'; why = "no control named '$($req.name)' in that window" }; break }
      $how = PressControl $el
      Start-Sleep -Milliseconds 250
      $answer = @{ ok = ($how -ne 'none'); how = $how; control = (Describe $el) }
      if ($how -eq 'none') { $answer.code = 'NOT_PRESSABLE'; $answer.why = 'the control exposes no way to press it and has no size on screen' }
    }
    'type' {
      $win = MatchWindow $req.title $req.pid $req.handle
      if (-not $win) { $answer = @{ ok = $false; code = 'NO_WINDOW'; why = "no window matching '$($req.title)' is open" }; break }
      FocusWindow $win
      $el = $null
      $reason = ''
      if ($req.name -or $req.automationId) {
        $el = FindControl $win $req.name $req.automationId
        if (-not $el) { $answer = @{ ok = $false; code = 'NO_CONTROL'; why = "no control named '$($req.name)' in that window" }; break }
        $reason = 'the control it was told to use'
      } else {
        # Nothing was named, so the target is resolved here and said out loud:
        # the focused control, or the window's only text control.
        $r = ResolveTextControl $win
        if (-not $r.ok) { $answer = $r; break }
        $el = $r.el
        $reason = $r.reason
      }
      try { $el.SetFocus() } catch {}
      Start-Sleep -Milliseconds 150
      $text = [string]$req.text
      $set = $false
      try {
        $vp = $el.GetCurrentPattern([System.Windows.Automation.ValuePattern]::Pattern)
        $vp.SetValue($text)
        $set = $true
      } catch {}
      if (-not $set) { SendText $text }
      Start-Sleep -Milliseconds 300
      # Read the value back out of the same control the text went into: before
      # and after are two readings of one element, not a guess about where the
      # keyboard was pointing.
      $readback = ReadValue $el
      $norm = { param($s) if ($null -eq $s) { return '' } return ($s -replace '\s+',' ').Trim() }
      $answer = @{
        ok = $true
        typed = $text
        method = $(if ($set) { 'value-pattern' } else { 'keys' })
        target = (Describe $el)
        target_reason = $reason
        readback = $readback
      }
      if ($null -eq $readback) {
        $answer.ok = $false
        $answer.code = 'NOT_VERIFIED'
        $answer.why = 'the text was typed, but this control exposes no value to read, so the result cannot be verified'
        $answer.matches = $null
      } else {
        $answer.matches = ((& $norm $readback) -eq (& $norm $text))
        if (-not $answer.matches) {
          $answer.code = 'READBACK_DIFFERS'
          $answer.why = 'the control does not show the text that was sent'
        }
      }
    }

    'keys' {
      $win = MatchWindow $req.title $req.pid $req.handle
      if (-not $win) { $answer = @{ ok = $false; code = 'NO_WINDOW'; why = "no window matching '$($req.title)' is open" }; break }
      FocusWindow $win
      if ($req.name -or $req.automationId) {
        $el = FindControl $win $req.name $req.automationId
        if ($el) { try { $el.SetFocus() } catch {} }
      }
      SendText ([string]$req.keys)
      if ($req.enter) { [System.Windows.Forms.SendKeys]::SendWait('{ENTER}') }
      Start-Sleep -Milliseconds ([int]$req.settle)
      $answer = @{ ok = $true; sent = [string]$req.keys }
      if ($req.readFrom) {
        $r = FindControl $win $req.readFrom $null
        if ($r) { $answer.readback = (ReadValue $r); $answer.matches = ((ReadValue $r) -like ('*' + $req.expect + '*')) }
        else { $answer.code = 'NO_CONTROL'; $answer.why = "the value should be read from '$($req.readFrom)' but that control is not there" }
      }
    }
    'target' {
      # Which control would the text go to? Answered before anything is typed,
      # so the plan can name it instead of hoping the keyboard lands right.
      $win = MatchWindow $req.title $req.pid $req.handle
      if (-not $win) { $answer = @{ ok = $false; code = 'NO_WINDOW'; why = "no window matching '$($req.title)' is open" }; break }
      $r = ResolveTextControl $win
      if (-not $r.ok) { $answer = $r; break }
      $answer = @{ ok = $true; reason = $r.reason; control = (Describe $r.el); value = (ReadValue $r.el) }
    }
    'read' {
      $win = MatchWindow $req.title $req.pid $req.handle
      if (-not $win) { $answer = @{ ok = $false; code = 'NO_WINDOW'; why = "no window matching '$($req.title)' is open" }; break }
      $el = FindControl $win $req.name $req.automationId
      if (-not $el) { $answer = @{ ok = $false; code = 'NO_CONTROL'; why = "no control named '$($req.name)' in that window" }; break }
      $answer = @{ ok = $true; value = (ReadValue $el); control = (Describe $el) }
    }
    'wait-text' {
      $deadline = (Get-Date).AddSeconds([double]$req.timeout)
      $found = $false
      $last = ''
      while ((Get-Date) -lt $deadline) {
        $win = MatchWindow $req.title $req.pid $req.handle
        if ($win) {
          $el = FindControl $win $req.name $null
          if ($el) {
            $last = [string](ReadValue $el)
            if ($last -like ('*' + $req.expect + '*')) { $found = $true; break }
          }
        }
        Start-Sleep -Milliseconds 300
      }
      $answer = @{ ok = $found; value = $last }
      if (-not $found) { $answer.code = 'TIMEOUT'; $answer.why = "no control showed '$($req.expect)' within $($req.timeout)s" }
    }
    'close' {
      $win = MatchWindow $req.title $req.pid $req.handle
      if (-not $win) { $answer = @{ ok = $false; code = 'NO_WINDOW'; why = "no window matching '$($req.title)' is open" }; break }
      try { $win.GetCurrentPattern([System.Windows.Automation.WindowPattern]::Pattern).Close() ; $answer = @{ ok = $true } }
      catch { $answer = @{ ok = $false; code = 'NO_CLOSE'; why = 'the window refused to close' } }
    }
  }
} catch {
  $answer = @{ ok = $false; code = 'DRIVER_FAILED'; why = ($_.Exception.Message -replace '"','') }
}
Out $answer
"""


def available():
    """Whether this machine can be driven at all, and why not when it cannot."""
    if not IS_WINDOWS:
        return {"ok": False, "code": "NOT_WINDOWS",
                "why": "driving programs uses Windows accessibility, and this is %s" % sys.platform}
    return {"ok": True}


def _decode(raw):
    """Read what PowerShell actually wrote.

    Windows PowerShell writes in the console's encoding, which on a runner can
    be UTF-16; reading that as UTF-8 turns the one message worth reading into
    rubbish. Both are tried, and the shape of the bytes decides.
    """
    if not raw:
        return ""
    if b"\x00" in raw[:64]:
        try:
            return raw.decode("utf-16-le")
        except UnicodeDecodeError:
            pass
    for enc in ("utf-8", "cp1252"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def _interpreters():
    """Which PowerShell to use, best first.

    PowerShell 7 is preferred where it exists: a single self-contained
    executable that does not load the managed engine Windows PowerShell 5.1
    needs. Windows PowerShell is the fallback, because it is always there.
    """
    found = []
    for name in ("pwsh", "powershell"):
        path = shutil.which(name)
        if path:
            found.append((name, path))
    return found


_SCRIPT_PATH = {"path": None}


def _script_path():
    if _SCRIPT_PATH["path"] and os.path.exists(_SCRIPT_PATH["path"]):
        return _SCRIPT_PATH["path"]
    fd, path = tempfile.mkstemp(prefix="ain-drive-", suffix=".ps1")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(PS_DRIVER)
    _SCRIPT_PATH["path"] = path
    return path


def _invoke(name, exe, request, timeout):
    env = dict(os.environ)
    env["AIN_DRIVE_REQ"] = json.dumps(request, ensure_ascii=False)
    # A script file rather than -Command: no quoting to get wrong and a short
    # command line. stdin is closed off, because a PowerShell handed an
    # unusable stdin can fail before it runs a line.
    cmd = [exe, "-NoLogo", "-NoProfile", "-NonInteractive",
           "-ExecutionPolicy", "Bypass", "-File", _script_path()]
    try:
        proc = subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, env=env, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"ok": False, "code": "TIMEOUT", "interpreter": name,
                "why": "the driver did not answer within %ss" % timeout}
    out = _decode(proc.stdout)
    err = _decode(proc.stderr)
    line = ""
    for candidate in reversed(out.split("\n")):
        candidate = candidate.strip()
        if candidate.startswith("{") and candidate.endswith("}"):
            line = candidate
            break
    if line:
        try:
            answer = json.loads(line)
        except ValueError as exc:
            return {"ok": False, "code": "BAD_ANSWER", "interpreter": name,
                    "why": "%s: %s" % (exc, line[-300:])}
        answer.setdefault("ok", False)
        answer["via"] = name
        return answer
    return {"ok": False, "code": "NO_ANSWER", "interpreter": name,
            "exit": proc.returncode,
            "why": "the driver printed nothing usable (exit %s): %s"
                   % (proc.returncode, (err or out)[-300:]),
            "stderr": err[-600:],
            "stderr_hex": proc.stderr[:120].hex(),
            "stdout_hex": proc.stdout[:120].hex()}


def _call(request, timeout=60):
    if not IS_WINDOWS:
        return dict(available(), op=request.get("op"))
    interpreters = _interpreters()
    if not interpreters:
        return {"ok": False, "code": "NO_POWERSHELL",
                "why": "no PowerShell on this machine, so nothing can be driven"}
    attempts = []
    for name, exe in interpreters:
        answer = _invoke(name, exe, request, timeout)
        if answer.get("code") != "NO_ANSWER":
            if attempts:
                answer["earlier_attempts"] = attempts
            return answer
        attempts.append(answer)
        # A managed-engine failure means this PowerShell cannot start at all
        # here; the next one is tried instead of reporting that as the answer.
        broke = ("managed Windows PowerShell" in (answer.get("stderr") or "")
                 or answer.get("exit") in (-65536, 0xFFFF0000))
        if not broke:
            break
    last = attempts[-1]
    last["attempts"] = attempts
    last["why"] = (last.get("why") or "") + " (tried: " + ", ".join(a.get("interpreter", "?") for a in attempts) + ")"
    return last


def probe():
    """What the driver is running on, for a runner we cannot see."""
    if not IS_WINDOWS:
        return dict(available(), ok=False)
    script = ('$v = $PSVersionTable.PSVersion.ToString(); '
              '$e = $PSVersionTable.PSEdition; '
              'Write-Output (ConvertTo-Json -Compress @{ ok = $true; version = $v; edition = $e })')
    fd, path = tempfile.mkstemp(prefix="ain-probe-", suffix=".ps1")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(script)
    out = []
    for name, exe in _interpreters():
        try:
            proc = subprocess.run([exe, "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                                   "-File", path], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, timeout=60)
        except Exception as exc:
            out.append({"interpreter": name, "ok": False, "why": str(exc)})
            continue
        out.append({"interpreter": name, "exit": proc.returncode,
                    "stdout": _decode(proc.stdout)[-400:],
                    "stderr": _decode(proc.stderr)[-400:],
                    "stderr_hex": proc.stderr[:120].hex()})
    return {"ok": any(a.get("exit") == 0 for a in out), "interpreters": out,
            "env_home": os.environ.get("HOME", ""), "env_userprofile": os.environ.get("USERPROFILE", ""),
            "psmodulepath": os.environ.get("PSModulePath", "")[:200]}


# ---------- the operations the screen and the tests use ----------

def windows():
    return _call({"op": "windows"})


def open_program(target, title=None, timeout=20):
    """Start a program and report the window it actually produced."""
    req = {"op": "open", "target": target, "timeout": timeout}
    if os.path.sep in target or (len(target) > 1 and target[1] == ":"):
        req["path"] = target
        req["target"] = os.path.basename(target)
    if title:
        req["title"] = title
    return _call(req, timeout=timeout + 30)


def tree(title=None, pid=None, depth=6, handle=None):
    return _call({"op": "tree", "title": title, "pid": pid, "depth": depth, "handle": handle})


def click(name, title=None, pid=None, automation_id=None, handle=None):
    return _call({"op": "click", "name": name, "title": title, "pid": pid,
                  "automationId": automation_id, "handle": handle})


def type_text(text, title=None, pid=None, name=None, automation_id=None, read_from=None, handle=None):
    return _call({"op": "type", "text": text, "title": title, "pid": pid, "handle": handle,
                  "name": name, "automationId": automation_id, "readFrom": read_from})


def keys(keys_text, title=None, pid=None, name=None, expect=None, read_from=None, settle=400,
         enter=False, handle=None):
    return _call({"op": "keys", "keys": keys_text, "title": title, "pid": pid, "name": name,
                  "expect": expect, "readFrom": read_from, "settle": settle, "enter": enter,
                  "handle": handle})


def target(title=None, pid=None, handle=None):
    """Which control the text would go to, and why that one."""
    return _call({"op": "target", "title": title, "pid": pid, "handle": handle})


def read(name, title=None, pid=None, automation_id=None, handle=None):
    return _call({"op": "read", "name": name, "title": title, "pid": pid,
                  "automationId": automation_id, "handle": handle})


def wait_text(expect, name=None, title=None, pid=None, timeout=15):
    return _call({"op": "wait-text", "expect": expect, "name": name, "title": title,
                  "pid": pid, "timeout": timeout}, timeout=timeout + 30)


def close(title=None, pid=None, handle=None):
    return _call({"op": "close", "title": title, "pid": pid, "handle": handle})


# ---------- prepare, then act, then prove it changed ----------

def _norm(value):
    return " ".join(str(value or "").split())


def prepare(title=None, pid=None, handle=None, control=None, action="click", text=None, expect=None):
    """Study the machine before touching it, and decide exactly what to do.

    His rule: no step and no decision until the thing has been looked at from
    every side. So this returns a decision record rather than acting: which
    window, which control, what it will do, and what it expects to see change.
    When the picture is ambiguous it refuses and lists the candidates instead
    of picking one and hoping.
    """
    if not IS_WINDOWS:
        return dict(available(), ok=False)
    found = windows()
    if not found.get("ok"):
        return {"ok": False, "code": found.get("code", "NO_WINDOWS"), "why": found.get("why", ""),
                "stage": "survey"}
    windows_seen = found.get("windows", [])

    def describe_window(w):
        return {"title": w.get("title"), "pid": w.get("pid"), "process": w.get("process"),
                "handle": w.get("handle"), "rect": w.get("rect")}

    candidates = []
    matched = ""
    if handle is not None:
        # The caller already knows which window it means, because an open just
        # returned it. That is used directly: no rule, no tiebreak, no guess
        # between two windows that look alike.
        candidates = [w for w in windows_seen if int(w.get("handle") or 0) == int(handle)]
        if candidates:
            matched = "the window given to it (pid %s, handle %s)" % (candidates[0].get("pid"), handle)
        else:
            return {"ok": False, "code": "NO_WINDOW", "stage": "survey",
                    "why": "the window it was given (handle %s) is not open any more" % handle,
                    "windows_seen": [describe_window(w) for w in windows_seen]}
    elif pid is not None:
        candidates = [w for w in windows_seen if int(w.get("pid") or 0) == int(pid)]
        if len(candidates) > 1:
            # Two windows from one process: a console and the window its host
            # draws, for example. Which one is meant is not something to guess
            # at, so it is refused and the caller is asked to say.
            return {"ok": False, "code": "AMBIGUOUS_WINDOW", "stage": "survey",
                    "why": "%d windows belong to pid %s; give the handle of the one you mean"
                           % (len(candidates), pid),
                    "candidates": [describe_window(c) for c in candidates]}
        if candidates:
            matched = "the only window of pid %s" % pid
    else:
        candidates = [w for w in windows_seen if title and title.lower() in (w.get("title") or "").lower()]
        if len(candidates) > 1:
            return {"ok": False, "code": "AMBIGUOUS_WINDOW", "stage": "survey",
                    "why": "%d windows match %r; give the handle of the one you mean" % (len(candidates), title),
                    "candidates": [describe_window(c) for c in candidates]}
        if candidates:
            matched = "the window whose title contains %r" % title
    if not candidates:
        return {"ok": False, "code": "NO_WINDOW", "stage": "survey",
                "why": "no open window matches %s" % ("handle %s" % handle if handle is not None
                                                      else ("pid %s" % pid if pid is not None else repr(title))),
                "windows_seen": [describe_window(w) for w in windows_seen]}
    window = candidates[0]
    survey = tree(title=None, pid=window["pid"])
    if not survey.get("ok"):
        return {"ok": False, "code": survey.get("code", "NO_TREE"), "stage": "survey",
                "why": survey.get("why", ""), "window": window}
    nodes = survey.get("nodes", [])
    resolved = None
    control_reason = ""
    if not control:
        # Nothing was named. Rather than type into whatever happens to have the
        # focus, the driver resolves the target now and the plan says which
        # control it picked and why.
        found_target = target(pid=window.get("pid"), handle=window.get("handle"))
        if found_target.get("ok"):
            resolved = found_target.get("control") or {}
            control = resolved.get("name") or resolved.get("automationId") or ""
            control_reason = found_target.get("reason") or ""
        elif found_target.get("code") == "AMBIGUOUS_CONTROL":
            return {"ok": False, "code": "AMBIGUOUS_CONTROL", "stage": "survey", "window": window,
                    "why": found_target.get("why", ""), "candidates": found_target.get("candidates")}
    matches = []
    if resolved is not None:
        matches = [resolved]
    elif control:
        matches = [n for n in nodes if n.get("name") == control]
        if not matches:
            matches = [n for n in nodes if control.lower() in (n.get("name") or "").lower()]
        if not matches:
            return {"ok": False, "code": "NO_CONTROL", "stage": "survey", "window": window,
                    "why": "no control named %r in that window" % control,
                    "controls_seen": [n.get("name") for n in nodes if n.get("name")][:20]}
        if len(matches) > 1:
            exact = [n for n in matches if n.get("name") == control]
            if len(exact) != 1:
                return {"ok": False, "code": "AMBIGUOUS_CONTROL", "stage": "survey", "window": window,
                        "why": "%d controls match %r" % (len(matches), control),
                        "candidates": [{"name": m.get("name"), "type": m.get("type")} for m in matches[:8]]}
            matches = exact
    target_node = matches[0] if matches else None
    before = (target_node or {}).get("value")
    plan = {
        "ok": True,
        "matched": matched,
        "window": {"title": window.get("title"), "pid": window.get("pid"),
                   "process": window.get("process"), "handle": window.get("handle")},
        "control": ({"name": target_node.get("name"), "type": target_node.get("type"),
                     "automationId": target_node.get("automationId")} if target_node else None),
        "control_reason": control_reason,
        "action": action,
        "text": text,
        "before": before,
        "expect": expect,
        "controls_in_window": len(nodes),
    }
    warnings = []
    if expect is None:
        warnings.append("no expected change was stated, so the result can only be described, not judged")
    if target_node is None:
        warnings.append("no text control could be resolved in that window, so the action goes to whatever has focus")
    elif control_reason:
        warnings.append("the control was resolved, not named: " + control_reason)
    plan["warnings"] = warnings
    return plan


def do(title=None, pid=None, handle=None, control=None, action="click", text=None, keys_text=None,
       expect=None, read_from=None, settle=400):
    """Prepare, act, then read the result back and say whether it changed."""
    plan = prepare(title=title, pid=pid, handle=handle, control=control, action=action, text=text, expect=expect)
    if not plan.get("ok"):
        return plan
    win_pid = plan["window"]["pid"]
    win_handle = plan["window"].get("handle")
    # The plan named the control; the action uses that same control, and the
    # read-back reads it back - one element, two readings.
    target_control = plan.get("control") or {}
    target_name = target_control.get("name") or None
    target_id = target_control.get("automationId") or None
    if action == "click":
        acted = click(target_name, pid=win_pid, handle=win_handle, automation_id=target_id)
    elif action == "type":
        acted = type_text(text or "", pid=win_pid, handle=win_handle, name=target_name,
                          automation_id=target_id, read_from=read_from)
    elif action == "keys":
        acted = keys(keys_text or "", pid=win_pid, handle=win_handle, name=target_name,
                     read_from=read_from, settle=settle)
    else:
        return {"ok": False, "code": "UNKNOWN_ACTION", "why": action, "plan": plan}
    record = {"ok": bool(acted.get("ok")), "plan": plan, "acted": acted, "verified": None}
    if not acted.get("ok"):
        record["code"] = acted.get("code", "ACTION_FAILED")
        record["why"] = acted.get("why", "")
        return record
    after = None
    # The value that matters is the one read out of the control the action went
    # into. The type operation reads it itself; anything else is read here.
    if acted.get("readback") is not None:
        after = acted.get("readback")
    elif read_from:
        read_back = read(read_from, pid=win_pid, handle=win_handle)
        after = read_back.get("value") if read_back.get("ok") else None
    elif target_name or target_id:
        read_back = read(target_name, pid=win_pid, handle=win_handle, automation_id=target_id)
        after = read_back.get("value") if read_back.get("ok") else None
    record["after"] = after
    if expect is not None:
        record["verified"] = expect in _norm(after)
        if not record["verified"]:
            record["ok"] = False
            record["code"] = "NOT_VERIFIED"
            record["why"] = "expected %r to appear, the control reads %r" % (expect, after)
    return record


def _log_action(action, answer):
    """Every action the driver takes goes into the observatory.

    He asked for a record he can check, so the log line is written here, next
    to the action, rather than by whoever called it. A refusal is logged too:
    what was not done is part of the record.
    """
    try:
        import ain_obs
    except Exception:
        return
    a = answer or {}
    ok = bool(a.get("ok"))
    window = a.get("window") or (a.get("plan") or {}).get("window") or {}
    control = a.get("control") or ((a.get("plan") or {}).get("control")) or {}
    subject = (window.get("title") or "") if isinstance(window, dict) else ""
    if control:
        subject = (subject + " / " + str(control.get("name") or "")).strip(" /")
    inputs = {
        "action": action,
        "window_handle": (window or {}).get("handle"),
        "window_pid": (window or {}).get("pid"),
        "control": control.get("name") if isinstance(control, dict) else None,
        "verified": a.get("verified"),
        "code": a.get("code"),
    }
    if ok:
        detail = "done" if action != "open" else "window found: %s" % (window.get("title") or "")
        if action == "do":
            detail = "verified" if a.get("verified") is True else "not verified"
    else:
        detail = (a.get("why") or a.get("code") or "refused")
    try:
        ain_obs.record("drive." + action, subject, {"name": "drive." + action,
                       "value": 1 if ok else 0, "inputs": inputs}, detail)
    except Exception:
        pass


def _emit(answer, as_json):
    if as_json:
        # In data mode the command did its job by answering: a refusal is an
        # answer, and the screen reads ok/code/why from it. Exit stays 0 so a
        # caller can tell "answered no" from "never answered".
        print(json.dumps(answer, ensure_ascii=False))
        return 0
    if answer.get("ok"):
        if answer.get("window"):
            w = answer["window"]
            print("window: %s (%s, pid %s)" % (w.get("title"), w.get("process"), w.get("pid")))
        if answer.get("windows") is not None:
            for w in answer["windows"]:
                print("  %s  [%s, pid %s]" % (w.get("title"), w.get("process"), w.get("pid")))
            if not answer["windows"]:
                print("  no visible windows")
        if answer.get("readback") is not None:
            print("read back: %r (matches: %s)" % (answer["readback"], answer.get("matches")))
        if answer.get("value") is not None and not answer.get("window"):
            print("value: %r" % (answer["value"],))
        if answer.get("how"):
            print("pressed with: %s" % answer["how"])
        if answer.get("count") is not None:
            print("controls: %s" % answer["count"])
        return 0
    print("could not: %s - %s" % (answer.get("code"), answer.get("why")))
    return 1


def _done(action, answer, as_json):
    """Log the action, then answer: the record is written before anything is
    reported, so a line exists for every action even if the caller goes away."""
    _log_action(action, answer)
    return _emit(answer, as_json)


def cmd_drive(args):
    action = getattr(args, "action", "windows")
    as_json = getattr(args, "json", False)
    if action == "windows":
        return _done(action, windows(), as_json)
    if action == "open":
        return _done(action, open_program(args.target, title=getattr(args, "title", None),
                                  timeout=getattr(args, "timeout", 20)), as_json)
    if action == "tree":
        return _done(action, tree(title=getattr(args, "title", None), pid=getattr(args, "pid", None),
                          handle=getattr(args, "handle", None)), as_json)
    if action == "click":
        return _done(action, click(args.name, title=getattr(args, "title", None), pid=getattr(args, "pid", None),
                           automation_id=getattr(args, "automation_id", None),
                           handle=getattr(args, "handle", None)), as_json)
    if action == "type":
        return _done(action, type_text(args.text, title=getattr(args, "title", None), pid=getattr(args, "pid", None),
                               name=getattr(args, "name", None), read_from=getattr(args, "read_from", None),
                               handle=getattr(args, "handle", None)), as_json)
    if action == "keys":
        return _done(action, keys(args.keys, title=getattr(args, "title", None), pid=getattr(args, "pid", None),
                          name=getattr(args, "name", None), expect=getattr(args, "expect", None),
                          read_from=getattr(args, "read_from", None),
                          enter=bool(getattr(args, "enter", False)),
                          handle=getattr(args, "handle", None)), as_json)
    if action == "read":
        return _done(action, read(args.name, title=getattr(args, "title", None), pid=getattr(args, "pid", None),
                          automation_id=getattr(args, "automation_id", None),
                          handle=getattr(args, "handle", None)), as_json)
    if action == "wait":
        return _done(action, wait_text(args.expect, name=getattr(args, "name", None), title=getattr(args, "title", None),
                               pid=getattr(args, "pid", None), timeout=getattr(args, "timeout", 15)), as_json)
    if action == "close":
        return _done(action, close(title=getattr(args, "title", None), pid=getattr(args, "pid", None),
                           handle=getattr(args, "handle", None)), as_json)
    if action == "probe":
        return _done(action, probe(), as_json)
    if action == "plan":
        what = "keys" if getattr(args, "keys", None) else ("type" if getattr(args, "text", None) else "click")
        return _done(action, prepare(title=getattr(args, "title", None), pid=getattr(args, "pid", None),
                             handle=getattr(args, "handle", None),
                             control=getattr(args, "name", None), action=what,
                             text=getattr(args, "text", None), expect=getattr(args, "expect", None)), as_json)
    if action == "do":
        what = "keys" if getattr(args, "keys", None) else ("type" if getattr(args, "text", None) else "click")
        return _done(action, do(title=getattr(args, "title", None), pid=getattr(args, "pid", None),
                        handle=getattr(args, "handle", None),
                        control=getattr(args, "name", None), action=what,
                        text=getattr(args, "text", None), keys_text=getattr(args, "keys", None),
                        expect=getattr(args, "expect", None),
                        read_from=getattr(args, "read_from", None)), as_json)
    print(json.dumps({"ok": False, "code": "UNKNOWN_ACTION", "why": action}))
    return 2


def add_subcommands(sub):
    p = sub.add_parser("drive", help="Open a program, read it, press it and type into it")
    p.add_argument("action", nargs="?", default="windows",
                   choices=["windows", "open", "tree", "click", "type", "keys", "read", "wait", "close",
                            "plan", "do", "probe"])
    p.add_argument("target", nargs="?", default=None, help="for open: a program name or a path")
    p.add_argument("--title", default=None, help="which window: part of its title")
    p.add_argument("--pid", type=int, default=None, help="which window: its process id")
    p.add_argument("--handle", type=int, default=None,
                   help="which window: the handle an open returned (the surest answer)")
    p.add_argument("--name", default=None, help="a control's name")
    p.add_argument("--automation-id", dest="automation_id", default=None)
    p.add_argument("--text", default=None, help="for type: what to write")
    p.add_argument("--keys", default=None, help="for keys: what to send, e.g. 7*8=")
    p.add_argument("--read-from", dest="read_from", default=None, help="read the result from this control")
    p.add_argument("--expect", default=None, help="for keys/wait: the text that must appear")
    p.add_argument("--enter", action="store_true", help="for keys: press Enter after the text")
    p.add_argument("--timeout", type=float, default=20)
    p.add_argument("--json", action="store_true", help="the answer as data")
    p.set_defaults(func=cmd_drive)
