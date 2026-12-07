#!/usr/bin/env python3
"""id 85 WS relay: byte-level replay for the plugin Worker's emulated SSLSocket.

The plugin Worker has no raw sockets, so the rule's Java SSLSocket I/O
(write handshake bytes, read 101, write WS frame, read wsnode) is replayed
through this relay over plain HTTP (sync XHR from the Worker).

Endpoints (all JSON, CORS *):
  GET  /healthz            -> {"ok": true}
  POST /wssock            -> {"host","port","bytes"(b64, may be ""),
                              "session"(optional), "read_timeout_ms"(opt),
                              "idle_ms"(opt)}
                             Opens (or reuses) a TLS connection to host:port,
                             sends bytes, reads until idle/closed/timeout.
                             -> {"session","bytes"(b64),"closed"}
  POST /wsnode            -> {"node"} : full exchange in one shot
                             (connect tcdn-ws.itouchtv.cn:3800, TLS, Upgrade,
                             send {"route":"getwsparam","message":node},
                             read frames until wsnode)
                             -> {"wsnode"} or {"error": ...}
  POST /preflight         -> {"url","headers"} : send OPTIONS with exactly
                             those headers to url (server-side, no browser
                             forbidden-header stripping) -> {"status"} or
                             {"error": ...} (502 only when no response)
  POST /fetch             -> {"url","method","headers","body"} : send request
                             server-side with exactly those headers, return
                             {"status","body"} (body as text)
  OPTIONS *               -> 204 (CORS preflight)

Sessions idle > 60s are closed by a cleanup thread.
Stdlib only. Run: python3 relay_id85.py [port]   (default 18080)
Baota: nohup python3 relay_id85.py 18080 > relay_id85.log 2>&1 &
"""
import base64
import json
import os
import socket
import ssl
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST_WS = "tcdn-ws.itouchtv.cn"
PORT_WS = 3800
SESSION_TTL = 60.0

_sessions = {}
_sessions_lock = threading.Lock()


def _now():
    return time.time()


def _cleanup_loop():
    while True:
        time.sleep(15)
        cut = _now() - SESSION_TTL
        with _sessions_lock:
            stale = [k for k, v in _sessions.items() if v["last"] < cut]
            for k in stale:
                try:
                    _sessions[k]["sock"].close()
                except Exception:
                    pass
                del _sessions[k]


def _proxy_from_env():
    """Sandbox egress goes through an HTTP proxy (https_proxy env). Baota has
    direct internet (no proxy env) -> direct connect. Override with
    ID85_PROXY=http://host:port or ID85_DIRECT=1."""
    if os.environ.get("ID85_DIRECT") == "1":
        return None
    p = os.environ.get("ID85_PROXY") or os.environ.get("HTTPS_PROXY") \
        or os.environ.get("https_proxy") or os.environ.get("ALL_PROXY") \
        or os.environ.get("all_proxy") or ""
    if not p:
        return None
    p = p.replace("http://", "").replace("https://", "").rstrip("/")
    if "@" in p:
        p = p.split("@", 1)[1]
    host, _, port = p.partition(":")
    return (host, int(port) if port else 3128)


def _tls_connect(host, port, timeout=10):
    proxy = _proxy_from_env()
    if proxy is None:
        raw = socket.create_connection((host, port), timeout=timeout)
    else:
        raw = socket.create_connection(proxy, timeout=timeout)
        raw.settimeout(timeout)
        raw.sendall(("CONNECT %s:%d HTTP/1.1\r\nHost: %s:%d\r\n\r\n"
                     % (host, port, host, port)).encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = raw.recv(4096)
            if not chunk:
                raise ConnectionError("proxy closed before CONNECT response")
            buf += chunk
        head = buf.decode("utf-8", "replace")
        if not head.startswith("HTTP/1.1 200") and not head.startswith("HTTP/1.0 200"):
            raise ConnectionError("proxy CONNECT refused: " + head.split("\r\n")[0])
    ctx = ssl.create_default_context()
    return ctx.wrap_socket(raw, server_hostname=host)


def _ws_frame_text(payload: bytes) -> bytes:
    mk = os.urandom(4)
    L = len(payload)
    fr = bytearray([0x81])
    if L < 126:
        fr.append(0x80 | L)
    elif L < 65536:
        fr += bytes([0x80 | 126, (L >> 8) & 255, L & 255])
    else:
        fr += bytes([0x80 | 127]) + L.to_bytes(8, "big")
    fr += mk
    fr += bytes(b ^ mk[i % 4] for i, b in enumerate(payload))
    return bytes(fr)


def _read_frames(sock, timeout=10):
    """Read WS frames until a text frame carrying wsnode, or timeout."""
    sock.settimeout(timeout)
    frames = []
    wsnode = ""
    for _ in range(5):
        h = sock.recv(2)
        if len(h) < 2:
            break
        b0, b1 = h[0], h[1]
        ln = b1 & 127
        if ln == 126:
            ln = int.from_bytes(sock.recv(2), "big")
        elif ln == 127:
            ln = int.from_bytes(sock.recv(8), "big")
        payload = b""
        while len(payload) < ln:
            chunk = sock.recv(ln - len(payload))
            if not chunk:
                break
            payload += chunk
        txt = payload.decode("utf-8", "replace")
        frames.append({"opcode": b0 & 15, "len": ln, "text": txt[:500]})
        try:
            j = json.loads(txt)
            if j.get("wsnode"):
                wsnode = j["wsnode"]
                break
        except Exception:
            pass
    return frames, wsnode


def do_wsnode_exchange(node, timeout=15):
    """One-shot: full getwsparam exchange. Returns (wsnode, frames, err)."""
    sock = _tls_connect(HOST_WS, PORT_WS, timeout=10)
    try:
        sock.settimeout(timeout)
        hs = ("GET /connect HTTP/1.1\r\nHost: %s:%d\r\nUpgrade: websocket\r\n"
              "Connection: Upgrade\r\nSec-WebSocket-Key: dGhlIHNhbXBsZSBub25jZQ==\r\n"
              "Sec-WebSocket-Version: 13\r\nOrigin: https://m.gdtv.cn\r\n"
              "User-Agent: Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36\r\n\r\n"
              % (HOST_WS, PORT_WS))
        sock.sendall(hs.encode())
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = sock.recv(4096)
            if not chunk:
                return "", [], "upgrade: connection closed before 101"
            buf += chunk
        head = buf.decode("utf-8", "replace")
        if " 101" not in head.split("\r\n")[0]:
            return "", [], "upgrade: not 101: " + head.split("\r\n")[0]
        msg = json.dumps({"route": "getwsparam", "message": node}).encode()
        sock.sendall(_ws_frame_text(msg))
        frames, wsnode = _read_frames(sock, timeout=timeout)
        if not wsnode:
            return "", frames, "no wsnode in frames"
        return wsnode, frames, ""
    finally:
        try:
            sock.close()
        except Exception:
            pass


def do_preflight(url, headers, timeout=10):
    """id86: send OPTIONS to url with exactly the given headers (server-side,
    so browser forbidden-header stripping does not apply). Returns the HTTP
    status code (any code counts: the rule only checks getResponseCode()>0).
    Raises on network-level failure (no response at all)."""
    req = urllib.request.Request(url, method="OPTIONS", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            r.read()
            return r.status
    except urllib.error.HTTPError as e:
        return e.code


def do_fetch(url, method, headers, body, timeout=15):
    """id86: send an HTTP request server-side with exactly the given headers
    (no browser forbidden-header stripping). Returns (status, body_text).
    Raises on network-level failure (no response at all)."""
    data = body.encode("utf-8") if isinstance(body, str) else None
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")


def _read_available(sock, total_timeout_ms, idle_ms):
    """Read until idle (no data for idle_ms) or total timeout or close."""
    total = total_timeout_ms / 1000.0
    idle = idle_ms / 1000.0
    out = bytearray()
    deadline = _now() + total
    sock.settimeout(idle)
    while True:
        if _now() >= deadline:
            break
        try:
            chunk = sock.recv(65536)
        except socket.timeout:
            break
        except OSError:
            return bytes(out), True
        if not chunk:
            return bytes(out), True
        out += chunk
    return bytes(out), False


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        sys.stderr.write("[%s] %s\n" % (time.strftime("%H:%M:%S"), fmt % args))

    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def _send_json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self._cors()
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self):
        if self.path == "/healthz":
            self._send_json(200, {"ok": True})
        else:
            self._send_json(404, {"error": "not found"})

    def do_POST(self):
        try:
            ln = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            ln = 0
        raw = self.rfile.read(ln) if ln > 0 else b""
        try:
            req = json.loads(raw.decode("utf-8") or "{}")
        except Exception:
            self._send_json(400, {"error": "bad json"})
            return
        if self.path == "/wsnode":
            node = req.get("node") or ""
            if not node:
                self._send_json(400, {"error": "missing node"})
                return
            try:
                wsnode, frames, err = do_wsnode_exchange(node)
            except Exception as e:
                self._send_json(502, {"error": repr(e)})
                return
            if err:
                self._send_json(502, {"error": err, "frames": frames})
            else:
                self._send_json(200, {"wsnode": wsnode})
            return
        if self.path == "/preflight":
            url = req.get("url") or ""
            headers = req.get("headers") or {}
            if not url or not isinstance(headers, dict):
                self._send_json(400, {"error": "missing url/headers"})
                return
            try:
                status = do_preflight(url, headers)
            except Exception as e:
                self._send_json(502, {"error": repr(e)})
                return
            self._send_json(200, {"status": status})
            return
        if self.path == "/fetch":
            url = req.get("url") or ""
            method = (req.get("method") or "GET").upper()
            headers = req.get("headers") or {}
            body = req.get("body")
            if not url or not isinstance(headers, dict):
                self._send_json(400, {"error": "missing url/headers"})
                return
            try:
                status, text = do_fetch(url, method, headers, body)
            except Exception as e:
                self._send_json(502, {"error": repr(e)})
                return
            self._send_json(200, {"status": status, "body": text})
            return
        if self.path == "/wssock":
            host = req.get("host") or ""
            try:
                port = int(req.get("port") or 0)
            except ValueError:
                port = 0
            if not host or not port:
                self._send_json(400, {"error": "missing host/port"})
                return
            try:
                data = base64.b64decode(req.get("bytes") or "")
            except Exception:
                self._send_json(400, {"error": "bad base64 bytes"})
                return
            read_timeout_ms = int(req.get("read_timeout_ms") or 8000)
            idle_ms = int(req.get("idle_ms") or 500)
            session = req.get("session") or ""
            with _sessions_lock:
                ent = _sessions.get(session) if session else None
            if ent is None:
                try:
                    sock = _tls_connect(host, port, timeout=10)
                except Exception as e:
                    self._send_json(502, {"error": "connect failed: " + repr(e)})
                    return
                import secrets
                session = secrets.token_hex(8)
                ent = {"sock": sock, "last": _now()}
                with _sessions_lock:
                    _sessions[session] = ent
            sock = ent["sock"]
            try:
                if data:
                    sock.sendall(data)
                out, closed = _read_available(sock, read_timeout_ms, idle_ms)
            except Exception as e:
                with _sessions_lock:
                    _sessions.pop(session, None)
                try:
                    sock.close()
                except Exception:
                    pass
                self._send_json(502, {"error": "socket io failed: " + repr(e)})
                return
            ent["last"] = _now()
            if closed:
                with _sessions_lock:
                    _sessions.pop(session, None)
                try:
                    sock.close()
                except Exception:
                    pass
            self._send_json(200, {"session": session,
                                  "bytes": base64.b64encode(out).decode(),
                                  "closed": closed})
            return
        self._send_json(404, {"error": "not found"})


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 18080
    threading.Thread(target=_cleanup_loop, daemon=True).start()
    srv = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print("id85 relay listening on 0.0.0.0:%d (/healthz /wssock /wsnode /preflight /fetch)" % port, flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
