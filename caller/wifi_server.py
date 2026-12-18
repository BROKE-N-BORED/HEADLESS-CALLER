"""Our own WiFi-calling system: the permanent centre of this tool.

A small SIP server that lives on the PC: extensions/accounts on our own
network, digest-authenticated REGISTER, calls between WiFi/IP endpoints,
a media relay so the server itself records every call to WAV, and the AI
caller (caller.sip_provider, pointed at this server) as just another
extension. Outside telephone numbers go through the standard trunk
plug-in (caller.sip_provider with a lawful provider account); a phone
bridge, if ever used, is only an optional adapter, not the system.

Passwords are never stored: extensions keep only the SIP HA1 hash in a
private 0600 file. Nothing is selected by default. Emergency numbers are
blocked. SIP/TCP + RTP/TCP are proven locally. This sandbox blocks UDP
sendto, so UDP transport and ordinary softphone compatibility are not yet
implemented/proven in the server; the trunk client already has UDP code.
"""
from __future__ import annotations

import audioop, hashlib, hmac, json, os, re, secrets, socket, struct
import threading, time, uuid, wave
from pathlib import Path
from queue import Queue, Empty

from . import core
from .sip_provider import SipMessage, _params

ROUTES = {
    "wifi-extensions": "calls between accounts on our own WiFi/IP network (the system)",
    "sip-trunk": "outside numbers via a lawful standard SIP trunk account (caller.sip_provider)",
    "phone-bridge-adapter": "optional only: an owner-offered SIM gateway/Text Call/recording route; not the permanent fix",
}


def _accounts_path() -> Path:
    return core.data_dir() / "wifi-accounts.json"


def _load_accounts() -> dict:
    p = _accounts_path()
    if not p.exists():
        return {"domain": None, "extensions": {}}
    if p.stat().st_mode & 0o077:
        raise ValueError("wifi-accounts.json must be private (chmod 600)")
    return json.loads(p.read_text())


def _save_accounts(data: dict):
    p = _accounts_path(); p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=2) + "\n"); p.chmod(0o600)


def extension_create(args: dict) -> dict:
    """Create an extension. The password comes from the runtime environment
    (CALLER_WIFI_NEW_PASSWORD) and only its SIP HA1 hash is stored."""
    ext, domain = str(args.get("extension") or ""), str(args.get("domain") or "")
    if not re.match(r"^[A-Za-z0-9._-]{1,32}$", ext) or not domain:
        raise ValueError("extension and domain must be chosen explicitly")
    if ext in ("911", "112", "999", "988"):
        raise ValueError("emergency numbers cannot be extensions")
    password = os.environ.get("CALLER_WIFI_NEW_PASSWORD")
    if not password:
        raise ValueError("set CALLER_WIFI_NEW_PASSWORD at runtime; passwords are never put in code or profiles")
    data = _load_accounts()
    if data["domain"] and data["domain"] != domain:
        raise ValueError(f"this network is already {data['domain']}")
    data["domain"] = domain
    data["extensions"][ext] = {
        "display_name": args.get("display_name"),
        "ha1": hashlib.md5(f"{ext}:{domain}:{password}".encode()).hexdigest(),
        "created": time.strftime("%Y-%m-%dT%H:%M:%S")}
    _save_accounts(data)
    return {"status": "created", "extension": ext, "domain": domain,
            "sip_uri": f"sip:{ext}@{domain}", "password_stored": False}


def extension_list(_: dict | None = None) -> dict:
    data = _load_accounts()
    return {"domain": data["domain"], "extensions": [
        {"extension": k, "display_name": v.get("display_name"),
         "sip_uri": f"sip:{k}@{data['domain']}"}
        for k, v in sorted(data["extensions"].items())],
        "selected_by_default": None}


def server_status(_: dict | None = None) -> dict:
    data = _load_accounts()
    return {"system": "our own WiFi/IP SIP server", "domain": data["domain"],
            "extensions": sorted(data["extensions"]), "routes": ROUTES,
            "selected_by_default": None,
            "boundary": "Our network calls are ours; outside numbers need a lawful trunk account/number."}


def _read_sip(sock, buffer: bytes):
    while b"\r\n\r\n" not in buffer:
        chunk = sock.recv(65535)
        if not chunk: return None, buffer
        buffer += chunk
    head, rest = buffer.split(b"\r\n\r\n", 1)
    m = re.search(rb"(?im)^Content-Length:\s*(\d+)", head)
    n = int(m.group(1)) if m else 0
    while len(rest) < n:
        chunk = sock.recv(65535)
        if not chunk: return None, buffer
        rest += chunk
    return SipMessage(head + b"\r\n\r\n" + rest[:n]), rest[n:]


def _sdp_media(body: str):
    c = re.search(r"(?m)^c=IN IP4 (\S+)", body or "")
    m = re.search(r"(?m)^m=audio (\d+) (\S+) ([0-9 ]+)", body or "")
    if not c or not m: return None
    return {"ip": c.group(1), "port": int(m.group(1)), "proto": m.group(2),
            "payloads": m.group(3).split()}


class _Conn:
    def __init__(self, server, sock, addr):
        self.server, self.sock, self.addr = server, sock, addr
        self.extension, self.responses, self.lock = None, Queue(), threading.Lock()
        threading.Thread(target=self._reader, daemon=True).start()

    def send(self, text: str):
        with self.lock:
            self.sock.sendall(text.encode())

    def _reader(self):
        buffer = b""
        try:
            while True:
                msg, buffer = _read_sip(self.sock, buffer)
                if msg is None: break
                self.server.log.append(msg.start)  # start lines only
                if msg.status:
                    self.responses.put(msg)
                else:
                    threading.Thread(target=self.server.handle,
                                     args=(self, msg), daemon=True).start()
        except OSError:
            pass
        finally:
            if self.extension and self.server.registered.get(self.extension) is self:
                del self.server.registered[self.extension]


class WifiSipServer:
    """Registrar + call router + media relay with server-side recording."""

    def __init__(self, host: str, port: int, domain: str, advertised_host: str | None = None):
        self.host, self.domain = host, domain
        # Bind may be 0.0.0.0; SIP/SDP must name an address endpoints can reach.
        self.advertised = advertised_host or host
        self.accounts = _load_accounts()
        if self.accounts["domain"] != domain:
            raise ValueError("domain does not match wifi-accounts.json")
        self.registered, self.log, self.calls, self.nonces = {}, [], [], {}
        self.sock = socket.socket(); self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind((host, port)); self.sock.listen(20)
        self.port = self.sock.getsockname()[1]
        self._stop = threading.Event()

    def start(self):
        threading.Thread(target=self._accept, daemon=True).start()
        return self

    def stop(self):
        self._stop.set()
        try: self.sock.close()
        except OSError: pass

    def _accept(self):
        while not self._stop.is_set():
            try: conn, addr = self.sock.accept()
            except OSError: return
            _Conn(self, conn, addr)

    # ------------------------------------------------------------- helpers
    def _respond(self, conn, msg, code, reason, extra=(), body="", to_tag=None):
        to = msg.header("to")
        if to_tag and ";tag=" not in to: to += f";tag={to_tag}"
        lines = [f"SIP/2.0 {code} {reason}"]
        lines += [f"Via: {v}" for v in msg.headers.get("via", [])]
        lines += [f"From: {msg.header('from')}", f"To: {to}",
                  f"Call-ID: {msg.header('call-id')}", f"CSeq: {msg.header('cseq')}",
                  *extra]
        if body: lines.append("Content-Type: application/sdp")
        lines.append(f"Content-Length: {len(body.encode())}")
        conn.send("\r\n".join(lines) + "\r\n\r\n" + body)
        self.log.append(f"SIP/2.0 {code} {reason}")

    def _challenge(self, conn, msg):
        nonce = secrets.token_hex(16); self.nonces[nonce] = time.time()
        self._respond(conn, msg, 401, "Unauthorized", extra=[
            f'WWW-Authenticate: Digest realm="{self.domain}", nonce="{nonce}", '
            'algorithm=MD5, qop="auth"'], to_tag=secrets.token_hex(4))

    def _authenticated(self, msg, method) -> str | None:
        # Re-read the small accounts file so an extension paired or rotated
        # while the server is running (caller.phone_home) works at once,
        # with no restart. A mismatched/unreadable file keeps the old copy.
        try:
            fresh = _load_accounts()
            if fresh.get("domain") == self.domain:
                self.accounts = fresh
        except (OSError, ValueError):
            pass
        p = _params(msg.header("authorization") or msg.header("proxy-authorization"))
        ext = p.get("username", "")
        account = self.accounts["extensions"].get(ext)
        if not account or p.get("nonce") not in self.nonces: return None
        ha2 = hashlib.md5(f"{method}:{p.get('uri','')}".encode()).hexdigest()
        if p.get("qop") == "auth":
            want = hashlib.md5(f"{account['ha1']}:{p['nonce']}:{p.get('nc','')}:"
                               f"{p.get('cnonce','')}:auth:{ha2}".encode()).hexdigest()
        else:
            want = hashlib.md5(f"{account['ha1']}:{p['nonce']}:{ha2}".encode()).hexdigest()
        return ext if hmac.compare_digest(want, p.get("response", "")) else None

    # -------------------------------------------------------------- routes
    def handle(self, conn, msg):
        method = msg.start.split(" ")[0].upper()
        if method == "REGISTER": return self._register(conn, msg)
        if method == "INVITE": return self._invite(conn, msg)
        if method == "OPTIONS": return self._respond(conn, msg, 200, "OK")
        if method in ("ACK", "CANCEL"): return  # dialog handled by the call thread
        if method == "BYE": return self._bye(conn, msg)
        self._respond(conn, msg, 405, "Method Not Allowed")

    def _register(self, conn, msg):
        ext = self._authenticated(msg, "REGISTER")
        if not ext: return self._challenge(conn, msg)
        conn.extension = ext; self.registered[ext] = conn
        expires = msg.header("expires", "3600")
        self._respond(conn, msg, 200, "OK", extra=[
            f"Contact: {msg.header('contact')};expires={expires}", f"Expires: {expires}"])

    def _invite(self, conn, msg):
        caller = self._authenticated(msg, "INVITE")
        if not caller: return self._challenge(conn, msg)
        uri = msg.start.split(" ")[1]
        target = re.sub(r"(?i)^sips?:", "", uri).split("@")[0].split(";")[0]
        if target in ("911", "112", "999", "988"):
            return self._respond(conn, msg, 403, "Emergency Numbers Blocked")
        if target not in self.accounts["extensions"]:
            return self._respond(conn, msg, 404, "Not An Extension On This Network",
                                 extra=["X-Caller-Route: outside numbers use the sip-trunk plug-in"])
        callee = self.registered.get(target)
        if callee is None:
            return self._respond(conn, msg, 480, "Extension Not Registered")
        caller_media = _sdp_media(msg.body)
        if not caller_media or "0" not in caller_media["payloads"]:
            return self._respond(conn, msg, 488, "PCMU Audio Required")
        call_id = uuid.uuid4().hex[:12]
        tag, branch = secrets.token_hex(4), "z9hG4bK" + secrets.token_hex(8)
        # Server SDP toward the callee: relay is passive-connect for TCP
        # endpoints (they listen), so this advertises the server itself.
        sdp = self._server_sdp()
        invite = "\r\n".join([
            f"INVITE sip:{target}@{self.domain} SIP/2.0",
            f"Via: SIP/2.0/TCP {self.advertised}:{self.port};branch={branch};rport",
            "Max-Forwards: 69",
            f"From: <sip:{caller}@{self.domain}>;tag={tag}",
            f"To: <sip:{target}@{self.domain}>",
            f"Call-ID: {call_id}@wifi-server", "CSeq: 1 INVITE",
            f"Contact: <sip:{caller}@{self.advertised}:{self.port};transport=tcp>",
            "Content-Type: application/sdp",
            f"Content-Length: {len(sdp.encode())}"]) + "\r\n\r\n" + sdp
        callee.send(invite); self.log.append(invite.split("\r\n")[0])
        try:
            while True:
                answer = callee.responses.get(timeout=180)
                if answer.status >= 200: break
        except Empty:
            return self._respond(conn, msg, 408, "Extension Did Not Answer")
        if answer.status >= 300:
            return self._respond(conn, msg, answer.status, "Extension Refused")
        callee_media = _sdp_media(answer.body)
        if not callee_media:
            return self._respond(conn, msg, 488, "Extension Sent No Audio")
        call = {"id": call_id, "caller": caller, "callee": target,
                "caller_conn": conn, "callee_conn": callee, "packets": [],
                "lock": threading.Lock(), "started": time.time(),
                "callee_call_id": f"{call_id}@wifi-server", "from_tag": tag,
                "to_tag": (re.search(r";tag=([^;\s]+)", answer.header("to")) or [None, ""])[1]}
        self.calls.append(call)
        # Media relay: connect to both passive RTP/TCP listeners, forward
        # packets both ways, keep every PCMU payload for the server WAV.
        a = socket.create_connection((caller_media["ip"], caller_media["port"]), timeout=10)
        b = socket.create_connection((callee_media["ip"], callee_media["port"]), timeout=10)
        a.settimeout(None); b.settimeout(None)  # a quiet turn is not a hangup
        call["media"] = (a, b)
        for src, dst, who in ((a, b, caller), (b, a, target)):
            threading.Thread(target=self._relay, args=(call, src, dst, who),
                             daemon=True).start()
        ack = "\r\n".join([
            f"ACK sip:{target}@{self.domain} SIP/2.0",
            f"Via: SIP/2.0/TCP {self.advertised}:{self.port};branch=z9hG4bK{secrets.token_hex(8)};rport",
            "Max-Forwards: 69", f"From: <sip:{caller}@{self.domain}>;tag={tag}",
            f"To: <sip:{target}@{self.domain}>" + (f";tag={call['to_tag']}" if call["to_tag"] else ""),
            f"Call-ID: {call_id}@wifi-server", "CSeq: 1 ACK", "Content-Length: 0"]) + "\r\n\r\n"
        callee.send(ack)
        self._respond(conn, msg, 200, "OK", body=self._server_sdp(),
                      extra=[f"Contact: <sip:{target}@{self.advertised}:{self.port};transport=tcp>"],
                      to_tag=secrets.token_hex(4))

    def _server_sdp(self):
        return "\r\n".join([
            "v=0", f"o=- {secrets.randbelow(10**9)} 1 IN IP4 {self.advertised}",
            "s=wifi-caller-server", f"c=IN IP4 {self.advertised}", "t=0 0",
            f"m=audio {self.port} TCP/RTP/AVP 0 101", "a=rtpmap:0 PCMU/8000",
            "a=rtpmap:101 telephone-event/8000", "a=fmtp:101 0-16",
            "a=ptime:20", "a=sendrecv", "a=setup:active", "a=connection:new"]) + "\r\n"

    @staticmethod
    def _relay(call, src, dst, who):
        buffer = b""
        try:
            while True:
                while len(buffer) < 2:
                    chunk = src.recv(65535)
                    if not chunk: return
                    buffer += chunk
                n = struct.unpack("!H", buffer[:2])[0]
                while len(buffer) < 2 + n:
                    chunk = src.recv(65535)
                    if not chunk: return
                    buffer += chunk
                frame, buffer = buffer[:2 + n], buffer[2 + n:]
                packet = frame[2:]
                if len(packet) >= 12 and (packet[1] & 0x7F) == 0:
                    with call["lock"]:
                        call["packets"].append((time.monotonic(), who, packet[12:]))
                dst.sendall(frame)
        except OSError:
            return

    def _bye(self, conn, msg):
        self._respond(conn, msg, 200, "OK")
        for call in self.calls:
            if conn in (call["caller_conn"], call["callee_conn"]) and not call.get("recorded"):
                other = call["callee_conn"] if conn is call["caller_conn"] else call["caller_conn"]
                try:
                    other.send("\r\n".join([
                        f"BYE sip:{call['callee']}@{self.domain} SIP/2.0",
                        f"Via: SIP/2.0/TCP {self.advertised}:{self.port};branch=z9hG4bK{secrets.token_hex(8)};rport",
                        "Max-Forwards: 69",
                        f"From: <sip:{call['caller']}@{self.domain}>;tag={call['from_tag']}",
                        f"To: <sip:{call['callee']}@{self.domain}>" + (f";tag={call['to_tag']}" if call["to_tag"] else ""),
                        f"Call-ID: {call['callee_call_id']}", "CSeq: 2 BYE",
                        "Content-Length: 0"]) + "\r\n\r\n")
                except OSError:
                    pass
                time.sleep(0.2)
                self._record(call)

    def _record(self, call):
        call["recorded"] = True
        out = core.data_dir() / "output"; out.mkdir(parents=True, exist_ok=True)
        packets = sorted(call["packets"])
        pcm = audioop.ulaw2lin(b"".join(p[2] for p in packets), 2) if packets else b""
        audio = out / f"wifi-{call['id']}.wav"
        with wave.open(str(audio), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000); w.writeframes(pcm)
        meta = {"status": "completed", "route": "wifi-extensions", "call_id": call["id"],
                "caller_extension": call["caller"], "callee_extension": call["callee"],
                "rtp_packets_recorded": len(packets),
                "packets_by_extension": {e: sum(1 for p in packets if p[1] == e)
                                         for e in (call["caller"], call["callee"])},
                "audio_path": str(audio), "duration_seconds": round(len(pcm) / 16000, 2),
                "recording": "server-side media relay, arrival order",
                "sip_messages": self.log}
        (out / f"wifi-{call['id']}.server.json").write_text(json.dumps(meta, indent=2) + "\n")
        call["result"] = meta
        for sock in call.get("media", ()):
            try: sock.close()
            except OSError: pass
        return meta


def serve(args: dict) -> dict:
    for f in ("host", "port", "domain", "duration_seconds"):
        if args.get(f) is None:
            raise ValueError(f"{f} must be chosen explicitly; nothing is selected by default")
    server = WifiSipServer(str(args["host"]), int(args["port"]), str(args["domain"])).start()
    try:
        time.sleep(float(args["duration_seconds"]))
    finally:
        server.stop()
    return {"status": "stopped", "port": server.port, "domain": server.domain,
            "registered": sorted(server.registered),
            "calls": [c.get("result") for c in server.calls], "sip_messages": server.log}
