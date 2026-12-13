#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""عين: طرق الجلب.

طريقتين:
  1. HTTP عادي (urllib) — سريع وخفيف.
  2. متصفح كروم الحقيقي، ببروفايل جوه .ain، بيتحكم فيه عن طريق DevTools (CDP)
     على localhost. دي الطريقة اللي بتتغلب على المواقع اللي بترفض أي حاجة
     مش متصفح حقيقي.

الوحدة دي ما بتقررش لوحدها إمتى تغيّر الطريقة؛ بتدي ain_mem الأدوات والسبب،
والقرار والتسجيل في ain_mem/crawl.log.
"""

import base64
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

from ain_core import VERSION as _VERSION

# كان مكتوب 1.4 بالثابت، والأداة 1.9.1: الموقع اللي بيقرا الاسم بيشوف نسخة غلط.
UA = "ain/%s (+personal memory tool)" % _VERSION
TIMEOUT = 25
CHROME_BOOT_SECONDS = 20


class BrowserUnavailable(Exception):
    """مفيش متصفح، أو مقدرتش أشغله. الرسالة بتقول السبب بالظبط."""


class BrowserRefused(Exception):
    """المتصفح فتح الصفحة والموقع رفضها (أو الصفحة مفيهاش رد)."""

    def __init__(self, reason, status=None, method="browser"):
        Exception.__init__(self, reason)
        self.reason = reason
        self.status = status
        self.method = method


# ------------------------------------------------------------------ HTTP عادي
def fetch_http(url, timeout=TIMEOUT, max_bytes=None):
    """طلب HTTP عادي. بيرجع dict، وبيرمي زي urllib لما الموقع يرفض."""
    req = urllib.request.Request(url, headers={
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.5",
        "Accept-Language": "ar,en;q=0.8",
    })
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        ctype = resp.headers.get("Content-Type", "")
        charset = resp.headers.get_content_charset() or "utf-8"
        limit = max_bytes or 4 * 1024 * 1024
        data = resp.read(limit + 1)
        # F85: الصفحة الكبيرة كانت بتتقص في صمت. بنقول إنها اتقصّت.
        truncated = len(data) > limit
        if truncated:
            data = data[:limit]
        return {"method": "http", "status": resp.status, "ctype": ctype,
                "charset": charset, "data": data, "seconds": time.time() - t0,
                "url": resp.geturl(), "truncated": truncated, "limit": limit}


# ------------------------------------------------------------------ إيجاد كروم
def chrome_candidates():
    """كل المسارات اللي بندور فيها على متصفح حقيقي، بالترتيب."""
    out = []
    if os.name == "nt":
        for env in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
            base = os.environ.get(env) or os.environ.get(env.title())
            if not base:
                continue
            out.append(os.path.join(base, "Google", "Chrome", "Application", "chrome.exe"))
            out.append(os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe"))
        for env in ("PROGRAMFILES(X86)", "PROGRAMFILES"):
            base = os.environ.get(env) or os.environ.get(env.title())
            if base:
                out.append(os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe"))
    else:
        out += ["/usr/bin/google-chrome", "/usr/bin/google-chrome-stable",
                "/opt/google/chrome/chrome", "/usr/bin/chromium",
                "/usr/bin/chromium-browser", "/usr/bin/microsoft-edge"]
    for name in ("chrome", "chrome.exe", "google-chrome", "chromium",
                 "msedge", "msedge.exe", "microsoft-edge"):
        found = shutil.which(name)
        if found:
            out.append(found)
    seen = set()
    uniq = []
    for path in out:
        if path and path not in seen:
            seen.add(path)
            uniq.append(path)
    return uniq


def find_chrome():
    forced = os.environ.get("AIN_CHROME")
    if forced:
        if os.path.isfile(forced):
            return forced
        return None
    for path in chrome_candidates():
        if os.path.isfile(path) and os.access(path, os.X_OK):
            return path
    return None


def browser_available():
    """(متاح؟, السبب لو مش متاح)"""
    path = find_chrome()
    if not path:
        forced = os.environ.get("AIN_CHROME")
        if forced:
            return False, "المسار اللي في AIN_CHROME مش موجود: %s" % forced
        if os.name == "nt":
            return False, "مفيش كروم ولا إيدج في المسارات المعروفة ولا في PATH"
        return False, "مفيش كروم ولا كروميوم ولا إيدج على الجهاز"
    return True, path


def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


# ------------------------------------------------------------------ WebSocket صغير
class _WS(object):
    """عميل WebSocket بالحد الأدنى (RFC 6455) كفاية لكلام CDP."""

    def __init__(self, url, timeout=TIMEOUT):
        parts = urllib.parse.urlsplit(url)
        host = parts.hostname or "127.0.0.1"
        port = parts.port or 80
        path = parts.path or "/"
        if parts.query:
            path += "?" + parts.query
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.sock.settimeout(timeout)
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        req = ("GET %s HTTP/1.1\r\nHost: %s:%d\r\nUpgrade: websocket\r\n"
               "Connection: Upgrade\r\nSec-WebSocket-Key: %s\r\n"
               "Sec-WebSocket-Version: 13\r\n\r\n" % (path, host, port, key))
        self.sock.sendall(req.encode("ascii"))
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise BrowserUnavailable("المتصفح قطع الاتصال قبل ما يرد على الـ WebSocket")
            buf += chunk
        head, rest = buf.split(b"\r\n\r\n", 1)
        first = head.split(b"\r\n")[0].decode("latin-1")
        if " 101 " not in first + " ":
            raise BrowserUnavailable("المتصفح رفض WebSocket: %s" % first.strip())
        self.buf = rest

    def _read(self, n):
        while len(self.buf) < n:
            chunk = self.sock.recv(65536)
            if not chunk:
                raise BrowserUnavailable("المتصفح قفل الاتصال في نص الكلام")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def _frame(self, opcode, payload):
        header = bytearray([0x80 | opcode])
        mask = os.urandom(4)
        n = len(payload)
        if n < 126:
            header.append(0x80 | n)
        elif n < 65536:
            header.append(0x80 | 126)
            header += struct.pack("!H", n)
        else:
            header.append(0x80 | 127)
            header += struct.pack("!Q", n)
        header += mask
        body = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        self.sock.sendall(bytes(header) + body)

    def send(self, text):
        self._frame(0x1, text.encode("utf-8"))

    def recv(self):
        chunks = b""
        while True:
            b1, b2 = self._read(2)
            fin = b1 & 0x80
            opcode = b1 & 0x0F
            masked = b2 & 0x80
            n = b2 & 0x7F
            if n == 126:
                n = struct.unpack("!H", self._read(2))[0]
            elif n == 127:
                n = struct.unpack("!Q", self._read(8))[0]
            mask = self._read(4) if masked else None
            payload = self._read(n)
            if mask:
                payload = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
            if opcode == 0x8:
                raise BrowserUnavailable("المتصفح قفل الـ WebSocket")
            if opcode == 0x9:
                self._frame(0xA, payload)
                continue
            if opcode == 0xA:
                continue
            chunks += payload
            if fin:
                return chunks.decode("utf-8", "replace")

    def close(self):
        try:
            self._frame(0x8, b"")
        except Exception:
            pass
        try:
            self.sock.close()
        except Exception:
            pass


# ------------------------------------------------------------------ المتصفح
class Browser(object):
    """كروم حقيقي ببروفايل جوه .ain، بيتحكم فيه عن طريق CDP."""

    def __init__(self, profile_dir, headed=False, timeout=TIMEOUT, say=None):
        self.profile_dir = profile_dir
        self.headed = headed
        self.timeout = timeout
        self.say = say or (lambda line="": None)
        self.proc = None
        self.ws = None
        self.port = None
        self.exe = None
        self._next_id = 0
        self.events = []
        self.launches = 0

    # ---- التشغيل
    def start(self):
        if self.ws is not None:
            return
        ok, why = browser_available()
        if not ok:
            raise BrowserUnavailable(why)
        self.exe = why
        os.makedirs(self.profile_dir, exist_ok=True)
        self.port = _free_port()
        args = [self.exe,
                "--remote-debugging-port=%d" % self.port,
                "--user-data-dir=%s" % self.profile_dir,
                "--no-first-run", "--no-default-browser-check",
                "--disable-extensions", "--disable-sync", "--disable-translate",
                "--disable-background-networking", "--disable-component-update",
                "--metrics-recording-only", "--mute-audio",
                "--disable-features=Translate,OptimizationHints",
                "about:blank"]
        if not self.headed:
            args.insert(1, "--headless=new")
        kwargs = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL,
                  "stdin": subprocess.DEVNULL}
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0) if not self.headed else 0
        try:
            self.proc = subprocess.Popen(args, **kwargs)
        except Exception as exc:
            raise BrowserUnavailable("مقدرتش أشغّل المتصفح (%s): %s"
                                     % (os.path.basename(self.exe), exc))
        self.launches += 1
        deadline = time.time() + CHROME_BOOT_SECONDS
        info = None
        while time.time() < deadline:
            if self.proc.poll() is not None:
                raise BrowserUnavailable("المتصفح قفل نفسه بعد ما اتشغّل (كود %s)"
                                         % self.proc.returncode)
            try:
                with urllib.request.urlopen("http://127.0.0.1:%d/json/version" % self.port,
                                            timeout=2) as resp:
                    info = json.loads(resp.read().decode("utf-8"))
                break
            except Exception:
                time.sleep(0.25)
        if not info:
            self.stop()
            raise BrowserUnavailable("المتصفح ما فتحش منفذ DevTools في %d ثانية"
                                     % CHROME_BOOT_SECONDS)
        ws_url = info.get("webSocketDebuggerUrl")
        if not ws_url:
            self.stop()
            raise BrowserUnavailable("المتصفح شغّل DevTools بس من غير عنوان WebSocket")
        self.ws = _WS(ws_url, timeout=self.timeout)

    def stop(self):
        if self.ws is not None:
            self.ws.close()
            self.ws = None
        if self.proc is not None:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=5)
            except Exception:
                try:
                    self.proc.kill()
                except Exception:
                    pass
            self.proc = None

    # ---- كلام CDP
    def _call(self, method, params=None, session=None, timeout=None):
        if self.ws is None:
            raise BrowserUnavailable("المتصفح مش شغال")
        self._next_id += 1
        msg_id = self._next_id
        payload = {"id": msg_id, "method": method, "params": params or {}}
        if session:
            payload["sessionId"] = session
        self.ws.send(json.dumps(payload))
        deadline = time.time() + (timeout or self.timeout)
        while True:
            if time.time() > deadline:
                raise BrowserRefused("المتصفح ما ردّش على %s في %d ثانية"
                                     % (method, timeout or self.timeout))
            raw = self.ws.recv()
            try:
                msg = json.loads(raw)
            except Exception:
                continue
            if msg.get("id") == msg_id:
                if "error" in msg:
                    raise BrowserRefused("CDP %s: %s" % (method, msg["error"].get("message")))
                return msg.get("result") or {}
            self.events.append(msg)

    def _take_events(self, name):
        picked = [e for e in self.events if e.get("method") == name]
        self.events = [e for e in self.events if e.get("method") != name]
        return picked

    # ---- صفحة واحدة
    def get(self, url):
        self.start()
        t0 = time.time()
        target = self._call("Target.createTarget", {"url": "about:blank"})
        target_id = target.get("targetId")
        if not target_id:
            raise BrowserRefused("المتصفح ما فتحش تاب جديد")
        session = None
        try:
            attached = self._call("Target.attachToTarget",
                                  {"targetId": target_id, "flatten": True})
            session = attached.get("sessionId")
            if not session:
                raise BrowserRefused("مقدرتش أتعلق بالتاب")
            self._call("Page.enable", {}, session)
            self._call("Network.enable", {}, session)
            self._take_events("Network.responseReceived")
            nav = self._call("Page.navigate", {"url": url}, session, timeout=self.timeout)
            if nav.get("errorText"):
                raise BrowserRefused("المتصفح فشل يفتح الصفحة: %s" % nav["errorText"])
            deadline = time.time() + self.timeout
            ready = ""
            while time.time() < deadline:
                res = self._call("Runtime.evaluate",
                                 {"expression": "document.readyState",
                                  "returnByValue": True}, session)
                ready = ((res.get("result") or {}).get("value") or "")
                if ready == "complete":
                    break
                time.sleep(0.2)
            if ready != "complete":
                raise BrowserRefused("الصفحة ما خلصتش تحميل في %d ثانية" % self.timeout)
            # وقت صغير للـ JS اللي بيكمّل الصفحة
            time.sleep(0.3)
            status = None
            for ev in self._take_events("Network.responseReceived"):
                params = ev.get("params") or {}
                resp = params.get("response") or {}
                if params.get("type") == "Document":
                    status = resp.get("status")
            html = self._call("Runtime.evaluate",
                              {"expression": "document.documentElement ? document.documentElement.outerHTML : ''",
                               "returnByValue": True}, session)
            ctype = self._call("Runtime.evaluate",
                               {"expression": "document.contentType || ''",
                                "returnByValue": True}, session)
            final = self._call("Runtime.evaluate",
                               {"expression": "location.href",
                                "returnByValue": True}, session)
            body = ((html.get("result") or {}).get("value") or "")
            kind = ((ctype.get("result") or {}).get("value") or "text/html")
            here = ((final.get("result") or {}).get("value") or url)
            if not body:
                raise BrowserRefused("الصفحة فتحت بس مفيهاش أي HTML", status=status)
            if status is not None and int(status) >= 400:
                raise BrowserRefused("الموقع رد %s للمتصفح" % status, status=status)
            return {"method": "browser", "status": status or 200,
                    "ctype": kind, "charset": "utf-8",
                    "data": body.encode("utf-8"),
                    "seconds": time.time() - t0, "url": here}
        finally:
            try:
                self._call("Target.closeTarget", {"targetId": target_id}, timeout=5)
            except Exception:
                pass


# ------------------------------------------------------------------ واجهة سهلة
_BROWSERS = {}


def fetch_browser(url, profile_dir, headed=False, timeout=TIMEOUT, say=None):
    """جلب صفحة بمتصفح حقيقي. بيعيد استخدام نفس المتصفح في نفس التشغيل."""
    key = (os.path.abspath(profile_dir), bool(headed))
    browser = _BROWSERS.get(key)
    if browser is None:
        browser = Browser(profile_dir, headed=headed, timeout=timeout, say=say)
        _BROWSERS[key] = browser
    try:
        return browser.get(url)
    except BrowserUnavailable:
        raise
    except BrowserRefused:
        raise


def close_browsers():
    for browser in list(_BROWSERS.values()):
        browser.stop()
    _BROWSERS.clear()
