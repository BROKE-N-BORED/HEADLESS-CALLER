"""Standard SIP provider account mode (WiFi/IP calling).

The WiFi/IP transport, SIP signalling, RTP audio, profiles, TTS and STT are
ours. Reaching a real telephone number still requires a lawful SIP provider
account/trunk and a number assigned by that provider: open-source software
is not itself a phone line, and no provider, account, number, transport,
voice, model or profile is selected by default here.

Credentials are read at runtime only, from environment variables or from a
private (0600) JSON config named by CALLER_SIP_CONFIG. They are never put in
code, profiles, fixtures, results, transcripts or logs. The From identity is
always the account username (no caller-ID spoofing), emergency destinations
are blocked, and the conversation engine always discloses AI + recording.
"""
from __future__ import annotations

import audioop
import hashlib
import json
import os
import re
import secrets
import socket
import struct
import tempfile
import time
import uuid
import wave
from dataclasses import dataclass
from pathlib import Path

from . import core

ENV = {
    "host": "CALLER_SIP_HOST", "port": "CALLER_SIP_PORT",
    "transport": "CALLER_SIP_TRANSPORT", "domain": "CALLER_SIP_DOMAIN",
    "username": "CALLER_SIP_USERNAME", "password": "CALLER_SIP_PASSWORD",
    "media_transport": "CALLER_SIP_MEDIA_TRANSPORT",
    "auth_username": "CALLER_SIP_AUTH_USERNAME",
}
REQUIRED = ("host", "port", "transport", "domain", "username", "password", "media_transport")


@dataclass
class SipConfig:
    host: str
    port: int
    transport: str          # "tcp" or "udp", chosen explicitly
    domain: str
    username: str
    password: str
    media_transport: str    # "rtp-udp" (normal providers) or "rtp-tcp"
    auth_username: str = ""

    def public(self) -> dict:
        # No host account identity, username or password in any result/log.
        return {"configured": True, "transport": self.transport,
                "media_transport": self.media_transport, "port": self.port,
                "credentials": "runtime environment/secure config only"}


def line_config_path() -> Path:
    """The private carrier-line file the paired phone app can store
    (caller.phone_home POST /line). Same JSON fields as CALLER_SIP_CONFIG,
    plus provider/number labels this module ignores."""
    return core.data_dir() / "sip-line.json"


def config_present() -> bool:
    return (bool(os.environ.get("CALLER_SIP_CONFIG"))
            or all(os.environ.get(ENV[k]) for k in REQUIRED)
            or line_config_path().is_file())


def load_config() -> SipConfig:
    # Priority: explicit CALLER_SIP_CONFIG, then a full runtime environment,
    # then the paired phone's stored line — so the program and the phone
    # use the same line without anyone copying credentials around.
    path = os.environ.get("CALLER_SIP_CONFIG")
    if not path and not all(os.environ.get(ENV[k]) for k in REQUIRED) \
            and line_config_path().is_file():
        path = str(line_config_path())
    if path:
        p = Path(path).expanduser()
        if not p.is_file():
            raise ValueError("CALLER_SIP_CONFIG file not found")
        if p.stat().st_mode & 0o077:
            raise ValueError("CALLER_SIP_CONFIG must be private (chmod 600)")
        values = json.loads(p.read_text())
        if not isinstance(values, dict):
            raise ValueError("secure SIP config must be a JSON object")
    else:
        values = {k: os.environ.get(v) for k, v in ENV.items()}
    missing = [k for k in REQUIRED if not str(values.get(k) or "").strip()]
    if missing:
        raise ValueError("SIP provider not configured; missing runtime fields: " + ", ".join(missing)
                         + " (nothing is selected by default)")
    cfg = SipConfig(
        host=str(values["host"]).strip(), port=int(values["port"]),
        transport=str(values["transport"]).strip().lower(),
        domain=str(values["domain"]).strip(), username=str(values["username"]).strip(),
        password=str(values["password"]),
        media_transport=str(values["media_transport"]).strip().lower(),
        auth_username=str(values.get("auth_username") or "").strip())
    if cfg.transport not in ("tcp", "udp"):
        raise ValueError("SIP transport must be explicitly tcp or udp")
    if cfg.media_transport not in ("rtp-udp", "rtp-tcp"):
        raise ValueError("media transport must be explicitly rtp-udp or rtp-tcp")
    if not 1 <= cfg.port <= 65535:
        raise ValueError("SIP port out of range")
    return cfg


def provider_status(_: dict | None = None) -> dict:
    if not config_present():
        return {"configured": False, "selected_by_default": None,
                "boundary": "WiFi/IP SIP transport is implemented; real numbers need a lawful provider account/number."}
    return {**load_config().public(), "selected_by_default": None,
            "boundary": "WiFi/IP SIP transport is ours; the provider account/number reaches real phone numbers."}


# ---------------------------------------------------------------- SIP wire

class SipMessage:
    def __init__(self, raw: bytes):
        head, _, body = raw.partition(b"\r\n\r\n")
        lines = head.decode("utf-8", "replace").split("\r\n")
        self.start = lines[0] if lines else ""
        self.headers: dict[str, list[str]] = {}
        for line in lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                self.headers.setdefault(k.strip().lower(), []).append(v.strip())
        self.body = body.decode("utf-8", "replace")

    @property
    def status(self) -> int:
        m = re.match(r"SIP/2\.0 (\d{3})", self.start)
        return int(m.group(1)) if m else 0

    def header(self, name: str, default: str = "") -> str:
        return (self.headers.get(name.lower()) or [default])[0]


def _params(text: str) -> dict:
    return {k.lower(): (q if q != "" else v) for k, q, v in
            re.findall(r'(\w+)\s*=\s*(?:"([^"]*)"|([^,\s]+))', text)}


def _digest(cfg: SipConfig, challenge: str, method: str, uri: str) -> str:
    p = _params(challenge)
    realm, nonce = p.get("realm", ""), p.get("nonce", "")
    if not realm or not nonce:
        raise RuntimeError("provider digest challenge lacked realm/nonce")
    algorithm = p.get("algorithm", "MD5").upper()
    h = {"MD5": hashlib.md5, "SHA-256": hashlib.sha256}.get(algorithm)
    if h is None:
        raise RuntimeError(f"unsupported digest algorithm {algorithm}")
    user = cfg.auth_username or cfg.username
    ha1 = h(f"{user}:{realm}:{cfg.password}".encode()).hexdigest()
    ha2 = h(f"{method}:{uri}".encode()).hexdigest()
    fields = [f'username="{user}"', f'realm="{realm}"', f'nonce="{nonce}"',
              f'uri="{uri}"', f"algorithm={algorithm}"]
    qop = [q.strip() for q in p.get("qop", "").split(",") if q.strip()]
    if "auth" in qop:
        cnonce, nc = secrets.token_hex(8), "00000001"
        response = h(f"{ha1}:{nonce}:{nc}:{cnonce}:auth:{ha2}".encode()).hexdigest()
        fields += [f"qop=auth", f"nc={nc}", f'cnonce="{cnonce}"']
    elif qop:
        raise RuntimeError("provider offered no supported digest qop")
    else:
        response = h(f"{ha1}:{nonce}:{ha2}".encode()).hexdigest()
    fields.append(f'response="{response}"')
    if p.get("opaque"):
        fields.append(f'opaque="{p["opaque"]}"')
    return "Digest " + ", ".join(fields)


class SipClient:
    """Small RFC 3261 client: REGISTER, INVITE/ACK/BYE, digest auth
    (401 WWW-Authenticate and 407 Proxy-Authenticate), SDP PCMU +
    telephone-event, Record-Route/Contact dialog target."""

    def __init__(self, cfg: SipConfig, timeout: float = 10.0):
        self.cfg, self.timeout, self.log = cfg, timeout, []
        self.buffer = b""
        self.tag = secrets.token_hex(4)
        self.cseq = 0
        self.call_id = f"{uuid.uuid4()}@caller"
        self.dialog = {}
        if cfg.transport == "tcp":
            self.sock = socket.create_connection((cfg.host, cfg.port), timeout=timeout)
        else:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.sock.settimeout(timeout)
            self.sock.connect((cfg.host, cfg.port))
        self.local_ip, self.local_port = self.sock.getsockname()[:2]

    def close(self):
        try: self.sock.close()
        except OSError: pass

    def _recv(self) -> SipMessage:
        if self.cfg.transport == "udp":
            msg = SipMessage(self.sock.recv(65535))
        else:
            while b"\r\n\r\n" not in self.buffer:
                chunk = self.sock.recv(65535)
                if not chunk: raise RuntimeError("SIP provider closed the connection")
                self.buffer += chunk
            head, rest = self.buffer.split(b"\r\n\r\n", 1)
            m = re.search(rb"(?im)^Content-Length:\s*(\d+)", head)
            n = int(m.group(1)) if m else 0
            while len(rest) < n:
                chunk = self.sock.recv(65535)
                if not chunk: raise RuntimeError("SIP provider closed mid-message")
                rest += chunk
            raw, self.buffer = head + b"\r\n\r\n" + rest[:n], rest[n:]
            msg = SipMessage(raw)
        self.log.append(msg.start)   # start lines only: never auth headers
        return msg

    def _request(self, method, uri, *, to_uri=None, body="", content_type=None,
                 extra=(), cseq=None, call_id=None, branch=None, to_tag=""):
        cfg = self.cfg
        if cseq is None:
            self.cseq += 1; cseq = self.cseq
        branch = branch or "z9hG4bK" + secrets.token_hex(8)
        lines = [f"{method} {uri} SIP/2.0",
                 f"Via: SIP/2.0/{cfg.transport.upper()} {self.local_ip}:{self.local_port};branch={branch};rport",
                 "Max-Forwards: 70",
                 f"From: <sip:{cfg.username}@{cfg.domain}>;tag={self.tag}",
                 f"To: <{to_uri or uri}>" + (f";tag={to_tag}" if to_tag else ""),
                 f"Call-ID: {call_id or self.call_id}",
                 f"CSeq: {cseq} {method}",
                 f"Contact: <sip:{cfg.username}@{self.local_ip}:{self.local_port};transport={cfg.transport}>",
                 "User-Agent: OpenSourceCaller/0.2",
                 "Allow: INVITE, ACK, BYE, CANCEL, OPTIONS",
                 *extra]
        if content_type: lines.append(f"Content-Type: {content_type}")
        lines.append(f"Content-Length: {len(body.encode())}")
        raw = ("\r\n".join(lines) + "\r\n\r\n" + body).encode()
        self.sock.sendall(raw) if self.cfg.transport == "tcp" else self.sock.send(raw)
        self.log.append(f"{method} {uri} SIP/2.0")
        return cseq, branch

    def _final(self) -> SipMessage:
        while True:
            msg = self._recv()
            if msg.status >= 200: return msg

    def _auth_header(self, msg, method, uri):
        if msg.status == 401 and msg.header("www-authenticate"):
            return "Authorization: " + _digest(self.cfg, msg.header("www-authenticate"), method, uri)
        if msg.status == 407 and msg.header("proxy-authenticate"):
            return "Proxy-Authorization: " + _digest(self.cfg, msg.header("proxy-authenticate"), method, uri)
        return None

    def register(self, expires: int) -> SipMessage:
        uri = f"sip:{self.cfg.domain}"
        me = f"sip:{self.cfg.username}@{self.cfg.domain}"
        extra = [f"Expires: {int(expires)}"]
        self._request("REGISTER", uri, to_uri=me, extra=extra)
        msg = self._final()
        auth = self._auth_header(msg, "REGISTER", uri)
        if auth:
            self._request("REGISTER", uri, to_uri=me, extra=[*extra, auth])
            msg = self._final()
        if not 200 <= msg.status < 300:
            raise RuntimeError(f"REGISTER failed: {msg.start}")
        return msg

    def invite(self, uri: str, sdp: str) -> SipMessage:
        self.call_id = f"{uuid.uuid4()}@caller"
        cseq, branch = self._request("INVITE", uri, body=sdp, content_type="application/sdp")
        msg = self._final()
        auth = self._auth_header(msg, "INVITE", uri)
        if auth:
            to_tag = (re.search(r";tag=([^;\s]+)", msg.header("to")) or [None, ""])[1]
            self._request("ACK", uri, cseq=cseq, branch=branch, to_tag=to_tag)
            cseq, branch = self._request("INVITE", uri, body=sdp,
                                         content_type="application/sdp", extra=[auth])
            msg = self._final()
        if not 200 <= msg.status < 300:
            raise RuntimeError(f"INVITE failed: {msg.start}")
        contact = re.search(r"<([^>]+)>", msg.header("contact"))
        self.dialog = {
            "uri": uri, "target": contact.group(1) if contact else uri,
            "to_tag": (re.search(r";tag=([^;\s]+)", msg.header("to")) or [None, ""])[1],
            "routes": list(reversed(msg.headers.get("record-route", []))),
            "invite_cseq": cseq}
        extra = [f"Route: {r}" for r in self.dialog["routes"]]
        self._request("ACK", self.dialog["target"], to_uri=uri, cseq=cseq,
                      to_tag=self.dialog["to_tag"], extra=extra)
        return msg

    def bye(self):
        if not self.dialog: return
        d = self.dialog
        extra = [f"Route: {r}" for r in d["routes"]]
        self._request("BYE", d["target"], to_uri=d["uri"], to_tag=d["to_tag"], extra=extra)
        msg = self._final()
        auth = self._auth_header(msg, "BYE", d["target"])
        if auth:
            self._request("BYE", d["target"], to_uri=d["uri"], to_tag=d["to_tag"],
                          extra=[*extra, auth])
            msg = self._final()
        self.dialog = {}
        return msg


# ------------------------------------------------------------------- media

class RtpMedia:
    """RTP PCMU (PT 0) + RFC 4733 DTMF (PT 101). rtp-udp is the normal
    provider media; rtp-tcp is RFC 4571 framing for TCP-only networks/tests."""

    def __init__(self, cfg: SipConfig, local_ip: str):
        self.cfg, self.sock, self.listener, self.buffer = cfg, None, None, b""
        self.remote = None
        self.dtmf_events = []   # RFC 4733 event codes received while listening
        self.seq = secrets.randbelow(30000)
        self.ts = secrets.randbelow(1_000_000)
        self.ssrc = secrets.randbits(32)
        if cfg.media_transport == "rtp-udp":
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.sock.bind((local_ip, 0))
            self.port = self.sock.getsockname()[1]
        else:
            self.listener = socket.socket()
            self.listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.listener.bind((local_ip, 0)); self.listener.listen(1)
            self.port = self.listener.getsockname()[1]

    def sdp(self, local_ip: str) -> str:
        proto = "RTP/AVP" if self.cfg.media_transport == "rtp-udp" else "TCP/RTP/AVP"
        lines = ["v=0", f"o=- {secrets.randbelow(10**9)} 1 IN IP4 {local_ip}",
                 "s=open-source-caller", f"c=IN IP4 {local_ip}", "t=0 0",
                 f"m=audio {self.port} {proto} 0 101", "a=rtpmap:0 PCMU/8000",
                 "a=rtpmap:101 telephone-event/8000", "a=fmtp:101 0-16",
                 "a=ptime:20", "a=sendrecv"]
        if self.cfg.media_transport == "rtp-tcp":
            lines += ["a=setup:passive", "a=connection:new"]
        return "\r\n".join(lines) + "\r\n"

    def connect(self, answer_sdp: str, timeout: float):
        c = re.search(r"(?m)^c=IN IP4 (\S+)", answer_sdp)
        m = re.search(r"(?m)^m=audio (\d+) (\S+) ([\d ]+)", answer_sdp)
        if not c or not m or "0" not in m.group(3).split():
            raise RuntimeError("provider SDP answer had no PCMU audio")
        self.dtmf_ok = "101" in m.group(3).split()
        self.remote = (c.group(1), int(m.group(1)))
        if self.listener is not None:
            self.listener.settimeout(timeout)
            self.sock, _ = self.listener.accept()
            self.listener.close(); self.listener = None

    def _send_packet(self, pt: int, payload: bytes, marker: bool, ts: int):
        packet = struct.pack("!BBHII", 0x80, (0x80 if marker else 0) | pt,
                             self.seq & 0xFFFF, ts & 0xFFFFFFFF, self.ssrc) + payload
        self.seq += 1
        if self.cfg.media_transport == "rtp-udp":
            self.sock.sendto(packet, self.remote)
        else:
            self.sock.sendall(struct.pack("!H", len(packet)) + packet)

    def send_pcm(self, pcm: bytes, pace: bool) -> int:
        mulaw = audioop.lin2ulaw(pcm, 2)
        packets = [mulaw[i:i + 160] for i in range(0, len(mulaw), 160)] or []
        start = time.monotonic()
        for i, payload in enumerate(packets):
            self._send_packet(0, payload, i == 0, self.ts)
            self.ts += len(payload)
            if pace:  # real lines want one 20 ms packet every 20 ms
                wait = start + (i + 1) * 0.02 - time.monotonic()
                if wait > 0: time.sleep(wait)
        return len(packets)

    def send_dtmf(self, digits: str) -> int:
        if digits and not getattr(self, "dtmf_ok", False):
            raise RuntimeError("provider did not accept telephone-event DTMF")
        events = {**{str(i): i for i in range(10)}, "*": 10, "#": 11,
                  "A": 12, "B": 13, "C": 14, "D": 15}
        sent = 0
        for digit in digits.upper():
            if digit not in events: raise ValueError(f"invalid DTMF digit {digit!r}")
            ts = self.ts
            for i, duration in enumerate((160, 320, 480, 640, 800, 800, 800)):
                end = 0x80 if i >= 4 else 0
                self._send_packet(101, struct.pack("!BBH", events[digit], end | 10, duration),
                                  i == 0, ts)
                sent += 1
            self.ts += 1600
        return sent

    def _recv_packet(self, timeout: float):
        self.sock.settimeout(max(0.01, timeout))
        if self.cfg.media_transport == "rtp-udp":
            return self.sock.recv(65535)
        while len(self.buffer) < 2:
            chunk = self.sock.recv(65535)
            if not chunk: raise RuntimeError("media connection closed")
            self.buffer += chunk
        n = struct.unpack("!H", self.buffer[:2])[0]
        while len(self.buffer) < 2 + n:
            chunk = self.sock.recv(65535)
            if not chunk: raise RuntimeError("media connection closed")
            self.buffer += chunk
        packet, self.buffer = self.buffer[2:2 + n], self.buffer[2 + n:]
        return packet

    def listen(self, first_timeout: float, silence: float, maximum: float):
        payloads, started, deadline = [], None, time.monotonic() + first_timeout
        while True:
            now = time.monotonic()
            if started and now - started >= maximum: break
            try:
                packet = self._recv_packet(silence if payloads else max(0.01, deadline - now))
            except (socket.timeout, TimeoutError, OSError, RuntimeError):
                break  # silence or the other side hung up
            if len(packet) >= 13 and (packet[1] & 0x7F) == 101:
                if packet[12] not in self.dtmf_events:
                    self.dtmf_events.append(packet[12])
            elif len(packet) >= 12 and (packet[1] & 0x7F) == 0:
                if started is None: started = time.monotonic()
                payloads.append(packet[12:])
        return (audioop.ulaw2lin(b"".join(payloads), 2) if payloads else b""), len(payloads)

    def close(self):
        for s in (self.sock, self.listener):
            if s:
                try: s.close()
                except OSError: pass


# --------------------------------------------------------------- operations

def _destination_uri(cfg: SipConfig, destination: str) -> str:
    check = core.destination_check(destination, mode="sip-provider")
    if not check["allowed"]:
        raise ValueError(check["reason"])
    d = str(destination).strip()
    if d.lower().startswith("sips:"):
        raise ValueError("SIPS/TLS is not implemented; choose a provider transport this tool supports")
    if d.lower().startswith("sip:"):
        if not re.match(r"(?i)^sip:[^@\s]+@[^@\s]+$", d): raise ValueError("invalid SIP URI")
        return d
    number = re.sub(r"[\s\-().]", "", d)
    if not re.match(r"^\+?\d{7,15}$", number):
        raise ValueError("destination must be a SIP URI or a phone number")
    return f"sip:{number}@{cfg.domain}"


def provider_register(args: dict) -> dict:
    if args.get("expires_seconds") is None or args.get("timeout_seconds") is None:
        raise ValueError("expires_seconds and timeout_seconds must be chosen explicitly")
    cfg = load_config()
    client = SipClient(cfg, timeout=float(args["timeout_seconds"]))
    try:
        msg = client.register(int(args["expires_seconds"]))
        return {"status": "registered", "provider": cfg.public(),
                "sip_messages": client.log, "response": msg.start}
    finally:
        client.close()


def _heard(stt, pcm: bytes) -> str:
    if not pcm: return ""
    import numpy as np
    samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
    if len(samples) < 2: return ""
    samples = np.interp(np.linspace(0, len(samples) - 1, len(samples) * 2),
                        np.arange(len(samples)), samples).astype(np.float32)
    segments, _ = stt.transcribe(samples, language="en", vad_filter=True)
    return " ".join(s.text.strip() for s in segments).strip()


def provider_call(args: dict, cfg: SipConfig | None = None) -> dict:
    """One explicitly authorised, profile-driven call through the runtime-
    configured SIP account. No bulk dialling, retries or commitments.
    ``cfg`` lets caller.phone_home point the same call machinery at our own
    home SIP server (the program extension) instead of the carrier line."""
    required = ("engine", "voice", "stt_model", "register_first", "pace_audio",
                "dtmf_digits", "timeout_seconds", "listen_timeout_seconds",
                "silence_seconds", "max_listen_seconds", "call_id")
    missing = [f for f in required if args.get(f) is None]
    if missing:
        raise ValueError("must be chosen explicitly (nothing selected by default): " + ", ".join(missing))
    if args.get("lawful_account_confirmed") is not True or args.get("destination_authorized") is not True:
        raise ValueError("lawful_account_confirmed and destination_authorized must both be true")
    if args["engine"] not in ("dynamic", "scripted", "ollama"):
        raise ValueError("engine must be dynamic or ollama")
    if args["engine"] == "ollama" and not args.get("model"):
        raise ValueError("model must be chosen explicitly")
    if args["register_first"] and args.get("expires_seconds") is None:
        raise ValueError("expires_seconds must be chosen explicitly")
    if not core.SLUG.match(str(args["call_id"])):
        raise ValueError("call_id must be a slug")
    prepared = core.prepare_call({**args, "call_mode": "sip-provider", "direction": "outbound"})
    conversation = core._make_conversation(args, prepared) if prepared["valid"] else None
    if not prepared["valid"]:
        return {"status": "invalid", **prepared}
    cfg = cfg or load_config()
    uri = _destination_uri(cfg, prepared["destination"])
    from faster_whisper import WhisperModel
    stt = WhisperModel(args["stt_model"], device="cpu", compute_type="int8",
                       download_root=str(core.BASE / "models" / "whisper"))
    client = SipClient(cfg, timeout=float(args["timeout_seconds"]))
    media = RtpMedia(cfg, client.local_ip)
    turns, combined, sent, received, dtmf = [], b"", 0, 0, 0
    try:
        if args["register_first"]:
            client.register(int(args["expires_seconds"]))
        answer = client.invite(uri, media.sdp(client.local_ip))
        media.connect(answer.body, float(args["timeout_seconds"]))
        dtmf = media.send_dtmf(str(args["dtmf_digits"]))
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)

            def listen():
                nonlocal combined, received
                pcm, n = media.listen(float(args["listen_timeout_seconds"]),
                                       float(args["silence_seconds"]),
                                       float(args["max_listen_seconds"]))
                received += n; combined += pcm + (b"\x00" * 4800 if pcm else b"")
                heard = _heard(stt, pcm)
                turns.append({"speaker": "callee", "role": "other", "spoken": None,
                              "heard_by_stt": heard, "rtp_packets": n})
                return heard

            def record_ai(text, pcm, n, turn=None):
                item = {"speaker": "caller", "role": "ai", "spoken": text,
                        "heard_by_stt": None, "rtp_packets": n}
                if turn:
                    item.update({k: turn[k] for k in
                                 ("action", "done", "source", "state", "hold",
                                  "relay_question_id", "online_source", "hold_audio",
                                  "phrased_by", "dtmf") if k in turn})
                turns.append(item)

            def speak(text, turn=None):
                nonlocal combined, sent, dtmf
                pcm = core._tts_pcm8k(text, args["voice"], tmp)
                n = media.send_pcm(pcm, bool(args["pace_audio"]))
                sent += n; combined += pcm + b"\x00" * 4800
                record_ai(text, pcm, n, turn)
                if turn and turn.get("dtmf"):
                    dtmf += media.send_dtmf(str(turn["dtmf"]))

            def send_hold(pcm, turn=None):
                nonlocal combined, sent
                n = media.send_pcm(pcm, bool(args["pace_audio"]))
                sent += n; combined += pcm
                record_ai("", pcm, n, turn)

            conversation.start()  # outbound waits for their greeting
            for _ in range(int(args.get("max_conversation_turns") or 24)):
                heard = listen()
                turn = conversation.respond(heard)
                delivered = core._deliver_turn(
                    turn, conversation, prepared, args, speak, send_hold)
                if conversation.done or (delivered and delivered.get("done")):
                    break
        client.bye()
    finally:
        media.close(); client.close()
    out = core.data_dir() / "output"; out.mkdir(parents=True, exist_ok=True)
    audio = out / f"{args['call_id']}.wav"
    with wave.open(str(audio), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000); w.writeframes(combined)
    transcript = out / f"{args['call_id']}.transcript.json"
    result = {"status": "completed", "mode": "sip-provider", "provider": cfg.public(),
              "destination": prepared["destination"], "profile_id": prepared["profile_id"],
              "engine": args["engine"], "model": args.get("model"), "voice": args["voice"],
              "stt_model": args["stt_model"], "sip_messages": client.log,
              "rtp_packets_sent": sent, "rtp_packets_received": received,
              "dtmf_packets": dtmf, "audio_path": str(audio),
              "transcript_path": str(transcript),
              "duration_seconds": round(len(combined) / 16000, 2), "turns": turns,
              "direction": "outbound", "purpose_type": prepared["purpose_type"],
              "conversation_state": conversation.snapshot(),
              "limits": prepared["limits"],
              "answers_collected": [t["heard_by_stt"] for t in turns if t["speaker"] == "callee"],
              "summary": f"Profile-driven SIP call using {prepared['profile_id']}; no commitment made by the tool.",
              "action_items": [], "follow_up": "Review the transcript and audio.",
              "boundary": "WiFi/IP transport is ours; the configured provider account/number reaches real phone numbers."}
    transcript.write_text(json.dumps(result, indent=2) + "\n")
    return result
