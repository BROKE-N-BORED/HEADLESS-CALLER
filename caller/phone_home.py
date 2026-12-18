"""The PC side of the phone app: pairing, presence, the shared line.

The PC is the home. Our own SIP server (caller.wifi_server) carries calls
between two extensions that set themselves up — ``phone`` (the app) and
``program`` (the AI caller) — and records them server-side. This module adds
the plumbing around it so nobody configures anything by hand:

- Pairing: the PC shows a short-lived 6-digit code; the app posts it once
  and gets its own generated extension password plus a pair token. The code
  is one-time, expires in minutes, and a handful of wrong tries kills it.
  Only the SIP HA1 hash is stored server-side for the phone (the existing
  wifi-accounts.json pattern); the program extension password lives in the
  private 0600 phone-home.json so the caller can register itself. Neither
  ever appears in code, profiles, results, or logs.
- Discovery: a UDP broadcast listener (port 5062) so the app can find the
  PC on the WiFi network without anyone typing an address.
- The shared line: if the app provisions a carrier number, it posts the
  line config (pair token required) and it is stored as the private 0600
  sip-line.json that caller.sip_provider already understands — program and
  phone use the same line and the same number.
- Handoff, honest v1: control-plane callback, NOT a live call transfer.
  The app can queue "have the program call me"; the request shows in
  phone_status and the next profile-driven phone_call rings the phone and
  clears it. SIP REFER transfer of a call already in progress is not
  implemented and is not claimed.

HTTP contract (the Android app is coded to exactly this):
  GET  /status  -> {"program_online", "phone_online", "number", "domain",
                    "sip_port"}
  POST /pair    {"code", "device_name"} -> {"extension", "password",
                    "domain", "sip_port", "program_extension", "pair_token"}
  POST /line    {pair_token, provider, number, sip_host, sip_port,
                    transport, domain, username, password, media_transport}
  POST /handoff {pair_token, action}
The pair token may also arrive as ``Authorization: Bearer <token>`` or an
``X-Pair-Token`` header. Everything is stdlib, hard $0, no signups, and the
fixed AI/recording disclosure and emergency block are the existing engine's,
unchanged. Ports: SIP/TCP 5060, pairing HTTP 5063, discovery UDP 5062.
"""
from __future__ import annotations

import contextlib
import hashlib
import hmac
import json
import os
import re
import secrets
import socket
import threading
import time
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from queue import Empty

try:
    import fcntl
except ImportError:                      # pragma: no cover - Linux target
    fcntl = None

from . import core, sip_provider, wifi_server

PHONE_EXTENSION = "phone"
PROGRAM_EXTENSION = "program"
DEFAULT_DOMAIN = "headless-caller.local"
DEFAULT_SIP_PORT = 5060
DEFAULT_PAIR_PORT = 5063
DISCOVERY_PORT = 5062
DISCOVERY_MESSAGE = "HEADLESS-CALLER-DISCOVER"
CODE_TTL_SECONDS = 300
MAX_CODE_ATTEMPTS = 5
HANDOFF_MODE = "control-plane-callback (queued program call; not a live call transfer)"

_THREAD_LOCK = threading.RLock()


# --------------------------------------------------------------- private state

def state_path() -> Path:
    return core.data_dir() / "phone-home.json"


def _write_private_json(path: Path, data: dict):
    """Atomic 0600 write: a crash never leaves a half-written credential file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(fd, (json.dumps(data, indent=2) + "\n").encode())
    finally:
        os.close(fd)
    tmp.chmod(0o600)
    os.replace(tmp, path)
    path.chmod(0o600)


@contextlib.contextmanager
def _locked():
    """One writer at a time across the GUI server, CLI, and MCP processes."""
    with _THREAD_LOCK:
        handle = None
        if fcntl is not None:
            core.data_dir().mkdir(parents=True, exist_ok=True)
            handle = open(core.data_dir() / ".phone-home.lock", "a+")
            fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            if handle is not None:
                fcntl.flock(handle, fcntl.LOCK_UN)
                handle.close()


def _read_state() -> dict:
    p = state_path()
    if not p.is_file():
        return {}
    if p.stat().st_mode & 0o077:
        raise ValueError("phone-home.json must be private (chmod 600)")
    return json.loads(p.read_text())


def _ha1(extension: str, domain: str, password: str) -> str:
    return hashlib.md5(f"{extension}:{domain}:{password}".encode()).hexdigest()


def ensure_setup(domain: str | None = None) -> dict:
    """Auto-configure the plumbing: domain, both extensions, program secret.

    Returns the private state (it carries the program password — internal
    use only, never a result). An existing WiFi network keeps its domain and
    its other extensions; ``phone`` starts with a random password that is
    thrown away, so it cannot register until a real pairing rotates it.
    """
    with _locked():
        state = _read_state()
        accounts = wifi_server._load_accounts()
        before = (json.dumps(state, sort_keys=True),
                  json.dumps(accounts, sort_keys=True))
        domain = accounts.get("domain") or state.get("domain") or domain or DEFAULT_DOMAIN
        state.update(version=1, domain=domain)
        state.setdefault("program_password", secrets.token_urlsafe(24))
        state.setdefault("phone", {"paired": False, "device_name": None,
                                   "paired_at": None, "pair_token_hash": None})
        state.setdefault("pairing", None)
        state.setdefault("handoff_requests", [])
        state.setdefault("server", None)
        accounts["domain"] = domain
        extensions = accounts.setdefault("extensions", {})
        extensions[PROGRAM_EXTENSION] = {
            "display_name": "HEADLESS-CALLER program",
            "ha1": _ha1(PROGRAM_EXTENSION, domain, state["program_password"]),
            "created": (extensions.get(PROGRAM_EXTENSION) or {}).get("created")
                       or time.strftime("%Y-%m-%dT%H:%M:%S")}
        if PHONE_EXTENSION not in extensions:
            extensions[PHONE_EXTENSION] = {
                "display_name": "Paired phone",
                "ha1": _ha1(PHONE_EXTENSION, domain, secrets.token_urlsafe(24)),
                "created": time.strftime("%Y-%m-%dT%H:%M:%S")}
        if json.dumps(accounts, sort_keys=True) != before[1]:
            wifi_server._save_accounts(accounts)
        if json.dumps(state, sort_keys=True) != before[0]:
            _write_private_json(state_path(), state)
        return state


def _update_state(change) -> dict:
    with _locked():
        state = _read_state()
        change(state)
        _write_private_json(state_path(), state)
        return state


def detect_lan_ip() -> str:
    """This PC's WiFi/LAN address, without sending anything anywhere."""
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if not ip.startswith(("127.", "169.254.")):
                return ip
    except OSError:
        pass
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect(("192.168.1.1", 9))   # routing lookup only, no packet
        return probe.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        probe.close()


def _server_info(state: dict) -> dict:
    info = dict(state.get("server") or {})
    return {"host": info.get("host") or detect_lan_ip(),
            "bind_host": info.get("bind_host") or "0.0.0.0",
            "sip_port": int(info.get("sip_port") or DEFAULT_SIP_PORT),
            "pair_port": int(info.get("pair_port") or DEFAULT_PAIR_PORT),
            "discovery_port": int(info.get("discovery_port") or DISCOVERY_PORT),
            "domain": state.get("domain") or DEFAULT_DOMAIN,
            "running": bool(info.get("running"))}


def _connect_host(info: dict) -> str:
    return "127.0.0.1" if info["bind_host"] in ("0.0.0.0", "::", "") else info["bind_host"]


# ------------------------------------------------------------------ the line

def _line_data() -> dict | None:
    p = sip_provider.line_config_path()
    if not p.is_file():
        return None
    if p.stat().st_mode & 0o077:
        raise ValueError("sip-line.json must be private (chmod 600)")
    data = json.loads(p.read_text())
    return data if isinstance(data, dict) else None


def line_status(_: dict | None = None) -> dict:
    """The shared carrier line, safe to show: no host account, no secret."""
    data = _line_data()
    if not data:
        return {"configured": False, "provider": None, "number": None,
                "boundary": "No carrier line yet; the phone app can add one, "
                            "or the PC and phone still call each other on WiFi."}
    return {"configured": True, "provider": data.get("provider"),
            "number": data.get("number"), "domain": data.get("domain"),
            "sip_port": data.get("port"), "transport": data.get("transport"),
            "media_transport": data.get("media_transport"),
            "credentials": "private 0600 sip-line.json only",
            "shared_by": "phone app and program caller"}


def _store_line(payload: dict) -> dict:
    fields = {
        "provider": payload.get("provider"), "number": payload.get("number"),
        "host": payload.get("sip_host") or payload.get("host"),
        "port": payload.get("sip_port") or payload.get("port"),
        "transport": str(payload.get("transport") or "").strip().lower(),
        "domain": payload.get("domain"), "username": payload.get("username"),
        "password": payload.get("password"),
        "media_transport": str(payload.get("media_transport") or "").strip().lower(),
    }
    missing = [k for k, v in fields.items() if not str(v or "").strip()]
    if missing:
        raise ValueError("line config missing: " + ", ".join(missing))
    number = str(fields["number"]).strip()
    if re.sub(r"\D", "", number) in ("911", "112", "999", "988") \
            or not re.match(r"^\+?[\d][\d\s\-().]{5,19}$", number):
        raise ValueError("number must be a real assigned phone number")
    if fields["transport"] not in ("tcp", "udp"):
        raise ValueError("transport must be tcp or udp")
    if fields["media_transport"] not in ("rtp-udp", "rtp-tcp"):
        raise ValueError("media_transport must be rtp-udp or rtp-tcp")
    fields["port"] = int(fields["port"])
    if not 1 <= fields["port"] <= 65535:
        raise ValueError("sip_port out of range")
    for key in ("provider", "host", "domain", "username"):
        fields[key] = str(fields[key]).strip()
    fields["number"] = number
    fields["password"] = str(fields["password"])
    if payload.get("auth_username"):
        fields["auth_username"] = str(payload["auth_username"]).strip()
    _write_private_json(sip_provider.line_config_path(), fields)
    return {"status": "stored", "provider": fields["provider"],
            "number": fields["number"], "shared_by": "phone app and program caller"}


# ------------------------------------------------------------------- pairing

def qr_payload(info: dict, code: str) -> dict:
    return {"type": "headless-caller-pair", "host": info["host"],
            "sip_port": info["sip_port"], "pair_port": info["pair_port"],
            "domain": info["domain"], "code": code}


def make_pair_code(args: dict | None = None, info: dict | None = None) -> dict:
    """Local operation (GUI/CLI/MCP on this PC): a fresh one-time code.

    Only a salted hash is stored, in the private state file, so the running
    server and a separate CLI process agree without a control port anyone
    on the network could ask for a code.
    """
    args = args or {}
    state = ensure_setup()
    info = info or _server_info(state)
    ttl = int(args.get("ttl_seconds") or CODE_TTL_SECONDS)
    ttl = max(30, min(ttl, 900))
    code = f"{secrets.randbelow(1_000_000):06d}"
    salt = secrets.token_hex(16)
    expires = time.time() + ttl
    _update_state(lambda s: s.update(pairing={
        "id": uuid.uuid4().hex[:12], "salt": salt,
        "code_hash": hashlib.sha256(f"{salt}:{code}".encode()).hexdigest(),
        "expires_at": expires, "attempts": 0}))
    payload = qr_payload(info, code)
    return {"code": code, "expires_at": expires, "expires_in_seconds": ttl,
            "host": info["host"], "sip_port": info["sip_port"],
            "pair_port": info["pair_port"], "domain": info["domain"],
            "server_running": info["running"], "qr_payload": payload,
            "qr_payload_text": json.dumps(payload, separators=(",", ":"))}


class _Refused(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


def _pair_device(payload: dict, info: dict) -> dict:
    code = re.sub(r"\s", "", str(payload.get("code") or ""))
    device = str(payload.get("device_name") or "").strip()[:80] or None
    with _locked():
        state = _read_state()
        pairing = state.get("pairing")
        if not pairing or time.time() > float(pairing.get("expires_at") or 0):
            state["pairing"] = None
            _write_private_json(state_path(), state)
            raise _Refused(403, "invalid or expired pairing code")
        digest = hashlib.sha256(f"{pairing['salt']}:{code}".encode()).hexdigest()
        if not re.match(r"^\d{6}$", code) \
                or not hmac.compare_digest(digest, pairing["code_hash"]):
            pairing["attempts"] = int(pairing.get("attempts") or 0) + 1
            dead = pairing["attempts"] >= MAX_CODE_ATTEMPTS
            if dead:
                state["pairing"] = None
            _write_private_json(state_path(), state)
            raise _Refused(429 if dead else 403,
                           "too many wrong codes; make a new code on the PC" if dead
                           else "invalid or expired pairing code")
        domain = state["domain"]
        password = secrets.token_urlsafe(24)
        token = secrets.token_urlsafe(32)
        accounts = wifi_server._load_accounts()
        accounts["extensions"][PHONE_EXTENSION] = {
            "display_name": device or "Paired phone",
            "ha1": _ha1(PHONE_EXTENSION, domain, password),
            "created": time.strftime("%Y-%m-%dT%H:%M:%S")}
        wifi_server._save_accounts(accounts)
        state["pairing"] = None                       # one-time, always
        state["phone"] = {"paired": True, "device_name": device,
                          "paired_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                          "pair_token_hash": hashlib.sha256(token.encode()).hexdigest()}
        _write_private_json(state_path(), state)
    return {"extension": PHONE_EXTENSION, "password": password, "domain": domain,
            "sip_port": info["sip_port"], "program_extension": PROGRAM_EXTENSION,
            "pair_token": token}


def _token_ok(token: str | None) -> bool:
    want = ((_read_state().get("phone") or {}).get("pair_token_hash"))
    return bool(token and want and hmac.compare_digest(
        hashlib.sha256(str(token).encode()).hexdigest(), want))


# ------------------------------------------------------------------- handoff

_QUEUE_ACTIONS = {"request_program_call", "program_call", "callback", "to_program",
                  "handoff_to_program", "transfer_to_program"}


def _handoff(payload: dict) -> dict:
    action = str(payload.get("action") or "").strip().lower()
    if action in ("cancel", "cancel_request"):
        _update_state(lambda s: s.update(handoff_requests=[]))
        return {"status": "cancelled", "mode": HANDOFF_MODE,
                "live_call_transferred": False}
    if action not in _QUEUE_ACTIONS:
        raise _Refused(400, "action must be request_program_call or cancel")
    request = {"id": uuid.uuid4().hex[:12], "action": "request_program_call",
               "note": str(payload.get("note") or "")[:500] or None,
               "created_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "status": "pending"}
    _update_state(lambda s: s.setdefault("handoff_requests", []).append(request))
    return {"status": "queued", "request_id": request["id"], "mode": HANDOFF_MODE,
            "live_call_transferred": False,
            "message": "The program will call the phone on its next profile-driven "
                       "phone_call; a call already in progress is not moved."}


# -------------------------------------------------------------- the home server

class PhoneHome:
    """SIP server + pairing HTTP + discovery + program presence, together."""

    def __init__(self, host: str = "0.0.0.0", sip_port: int = DEFAULT_SIP_PORT,
                 pair_port: int = DEFAULT_PAIR_PORT,
                 discovery_port: int = DISCOVERY_PORT, domain: str | None = None,
                 advertised_host: str | None = None, inbound_args: dict | None = None):
        self.host, self.domain = host, domain
        self._ports = (int(sip_port), int(pair_port), int(discovery_port))
        self.advertised_host = advertised_host
        # Optional: a profile the program answers with when the phone dials
        # it. Nothing is selected by default; without it the program is
        # present and reachable but politely unavailable (480), never silent.
        self.inbound_args = inbound_args
        self.sip = self.http = self._discovery = self._endpoint = None
        self.discovery_error = self.presence_error = None
        self._stop = threading.Event()

    # -- lifecycle
    def start(self) -> "PhoneHome":
        state = ensure_setup(self.domain)
        self.domain = state["domain"]
        sip_port, pair_port, discovery_port = self._ports
        self.advertised_host = self.advertised_host or (
            self.host if self.host not in ("0.0.0.0", "::", "") else detect_lan_ip())
        self.sip = wifi_server.WifiSipServer(
            self.host, sip_port, self.domain,
            advertised_host=self.advertised_host).start()
        try:
            self.http = ThreadingHTTPServer((self.host, pair_port), _PairingHandler)
        except OSError:
            self.sip.stop()
            raise
        self.http.home = self
        self.sip_port = self.sip.port
        self.pair_port = self.http.server_address[1]
        self.discovery_port = discovery_port
        self._start_discovery()
        info = self.info(running=True)
        _update_state(lambda s: s.update(server={
            "host": info["host"], "bind_host": self.host, "sip_port": self.sip_port,
            "pair_port": self.pair_port, "discovery_port": self.discovery_port,
            "running": True, "started_at": time.strftime("%Y-%m-%dT%H:%M:%S")}))
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self._register_program()          # present before anyone asks
        threading.Thread(target=self._presence_loop, daemon=True).start()
        return self

    def stop(self):
        self._stop.set()
        if self._endpoint is not None:
            self._endpoint.close(); self._endpoint = None
        if self._discovery is not None:
            self._discovery.close(); self._discovery = None
        if self.http is not None:
            self.http.shutdown(); self.http.server_close(); self.http = None
        if self.sip is not None:
            self.sip.stop(); self.sip = None
        with contextlib.suppress(Exception):
            _update_state(lambda s: (s.get("server") or {}).update(running=False))

    def info(self, running: bool | None = None) -> dict:
        return {"host": self.advertised_host, "bind_host": self.host,
                "sip_port": self.sip_port, "pair_port": self.pair_port,
                "discovery_port": self.discovery_port, "domain": self.domain,
                "running": (self.sip is not None) if running is None else running}

    def status(self) -> dict:
        """The exact GET /status contract."""
        line = _line_data() or {}
        registered = self.sip.registered if self.sip else {}
        return {"program_online": PROGRAM_EXTENSION in registered,
                "phone_online": PHONE_EXTENSION in registered,
                "number": line.get("number"), "domain": self.domain,
                "sip_port": self.sip_port}

    def make_pair_code(self, args: dict | None = None) -> dict:
        return make_pair_code(args, info=self.info())

    # -- discovery (UDP broadcast; some sandboxes block UDP outright)
    def _start_discovery(self):
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.bind((self.host, self.discovery_port))
            sock.settimeout(0.5)
        except OSError as e:
            self.discovery_error = str(e)
            return
        self._discovery = sock
        self.discovery_port = sock.getsockname()[1]
        threading.Thread(target=self._discovery_loop, daemon=True).start()

    def _discovery_loop(self):
        while not self._stop.is_set() and self._discovery is not None:
            try:
                data, addr = self._discovery.recvfrom(2048)
            except (socket.timeout, TimeoutError):
                continue
            except OSError as e:
                self.discovery_error = str(e)
                return
            if data.decode("utf-8", "replace").strip() != DISCOVERY_MESSAGE:
                continue
            reply = {"host": self.advertised_host, "sip_port": self.sip_port,
                     "pair_port": self.pair_port, "domain": self.domain}
            with contextlib.suppress(OSError):
                self._discovery.sendto(json.dumps(reply).encode(), addr)

    # -- program presence
    def _register_program(self):
        from .wifi_endpoint import WifiEndpoint
        state = _read_state()
        endpoint = WifiEndpoint(_connect_host(self.info()), self.sip_port, self.domain,
                                PROGRAM_EXTENSION, timeout=15,
                                password=state["program_password"])
        endpoint.register(3600)
        self._endpoint = endpoint

    def _presence_loop(self):
        while not self._stop.is_set():
            try:
                if self.sip is None:
                    return
                if PROGRAM_EXTENSION not in self.sip.registered:
                    if self._endpoint is not None:
                        self._endpoint.close(); self._endpoint = None
                    self._register_program()
                endpoint = self._endpoint
                conn = self.sip.registered.get(PROGRAM_EXTENSION)
                if endpoint is None or conn is None:
                    time.sleep(0.3); continue
                if conn.addr[1] != endpoint.client.local_port:
                    time.sleep(0.5); continue   # a phone_call holds the line; don't steal it
                try:
                    msg = endpoint.requests.get(timeout=0.5)
                except Empty:
                    continue
                method = msg.start.split(" ")[0].upper()
                if method == "INVITE" and self.inbound_args:
                    endpoint.requests.put(msg)  # answer_conversation picks it up
                    args = dict(self.inbound_args)
                    args.setdefault("call_id",
                                    time.strftime("phone-inbound-%Y%m%d-%H%M%S"))
                    endpoint.answer_conversation(args)
                elif method == "INVITE":
                    endpoint._respond(msg, 480, "Program Present, No Call Profile Chosen")
                elif method in ("BYE", "OPTIONS"):
                    endpoint._respond(msg, 200, "OK")
            except Exception as e:              # presence retries; never kills the home
                self.presence_error = repr(e)
                time.sleep(1.0)


class _PairingHandler(BaseHTTPRequestHandler):
    server_version = "HeadlessCaller/1.0"

    def log_message(self, *args):        # no request logging, ever
        pass

    def _json(self, status: int, data: dict):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _payload(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length > 65536:
            raise _Refused(413, "request too large")
        raw = self.rfile.read(length) if length else b"{}"
        try:
            data = json.loads(raw or b"{}")
        except ValueError:
            raise _Refused(400, "JSON object required")
        if not isinstance(data, dict):
            raise _Refused(400, "JSON object required")
        return data

    def _token(self, payload: dict):
        auth = self.headers.get("Authorization") or ""
        return (payload.get("pair_token") or self.headers.get("X-Pair-Token")
                or (auth[7:].strip() if auth.lower().startswith("bearer ") else None))

    def do_GET(self):
        if self.path.split("?")[0] == "/status":
            return self._json(200, self.server.home.status())
        return self._json(404, {"error": "not found"})

    def do_POST(self):
        home, path = self.server.home, self.path.split("?")[0]
        try:
            payload = self._payload()
            if path == "/pair":
                return self._json(200, _pair_device(payload, home.info()))
            if path in ("/line", "/handoff"):
                if not _token_ok(self._token(payload)):
                    raise _Refused(401, "paired phone token required")
                return self._json(200, _store_line(payload) if path == "/line"
                                  else _handoff(payload))
            return self._json(404, {"error": "not found"})
        except _Refused as e:
            return self._json(e.status, {"error": e.message})
        except ValueError as e:
            return self._json(400, {"error": str(e)})


# --------------------------------------------------------- CLI / MCP operations

def _live_status(info: dict) -> dict | None:
    try:
        with urllib.request.urlopen(
                f"http://{_connect_host(info)}:{info['pair_port']}/status",
                timeout=1.5) as response:
            data = json.loads(response.read())
        return data if data.get("domain") == info["domain"] else None
    except Exception:
        return None


def phone_status(_: dict | None = None) -> dict:
    state = ensure_setup()
    info, line = _server_info(state), _line_data() or {}
    live = _live_status(info) if info["running"] else None
    phone = state.get("phone") or {}
    return {"server_running": live is not None,
            "program_online": bool(live and live["program_online"]),
            "phone_online": bool(live and live["phone_online"]),
            "phone_paired": bool(phone.get("paired")),
            "device_name": phone.get("device_name"),
            "number": line.get("number"), "provider": line.get("provider"),
            "domain": info["domain"], "host": info["host"],
            "sip_port": info["sip_port"], "pair_port": info["pair_port"],
            "discovery_port": info["discovery_port"],
            "phone_extension": PHONE_EXTENSION,
            "program_extension": PROGRAM_EXTENSION,
            "pending_handoffs": state.get("handoff_requests") or [],
            "handoff_mode": HANDOFF_MODE}


def phone_pair_code(args: dict | None = None) -> dict:
    result = make_pair_code(args or {})
    result["server_running"] = phone_status()["server_running"]
    if not result["server_running"]:
        result["note"] = "Open HEADLESS-CALLER on the PC first, then enter this code."
    return result


def phone_call(args: dict) -> dict:
    """The program rings the paired phone, profile-driven.

    Same profile, disclosure, TTS/STT, recording and transcript as every
    other call; only the plumbing is automatic (home server, program
    extension, registration). The destination is the phone extension and
    nothing else — emergency numbers are blocked here and again in the
    server, and outside numbers belong to sip_provider_call on the line.
    """
    args = dict(args or {})
    state = ensure_setup()
    info = _server_info(state)
    brief = dict(args.get("brief") or {})
    wanted = str(brief.get("destination") or "").strip()
    if wanted:
        check = core.destination_check(wanted, mode="sip-provider")
        if not check["allowed"]:
            raise ValueError(check["reason"])
        if wanted not in (PHONE_EXTENSION, f"sip:{PHONE_EXTENSION}@{info['domain']}"):
            raise ValueError("phone_call only rings the paired phone; "
                             "outside numbers use sip_provider_call")
    if not (state.get("phone") or {}).get("paired"):
        raise ValueError("no phone is paired yet; open HEADLESS-CALLER and pair it first")
    live = _live_status(info)
    if live is None:
        raise ValueError("the PC home server is not running; open HEADLESS-CALLER first")
    brief["destination"] = f"sip:{PHONE_EXTENSION}@{info['domain']}"
    args["brief"] = brief
    for key, value in (("register_first", True), ("expires_seconds", 3600),
                       ("pace_audio", True), ("dtmf_digits", ""),
                       ("timeout_seconds", 30), ("listen_timeout_seconds", 60),
                       ("silence_seconds", 0.8), ("max_listen_seconds", 30),
                       ("lawful_account_confirmed", True),
                       ("destination_authorized", True),
                       ("call_id", time.strftime("phone-call-%Y%m%d-%H%M%S"))):
        args.setdefault(key, value)
    cfg = sip_provider.SipConfig(
        host=_connect_host(info), port=info["sip_port"], transport="tcp",
        domain=info["domain"], username=PROGRAM_EXTENSION,
        password=state["program_password"], media_transport="rtp-tcp")
    result = sip_provider.provider_call(args, cfg=cfg)
    if result.get("status") == "completed":
        cleared = []
        def consume(s):
            cleared.extend(s.get("handoff_requests") or [])
            s["handoff_requests"] = []
        _update_state(consume)
        result.update(mode="phone-home", phone_extension=PHONE_EXTENSION,
                      program_extension=PROGRAM_EXTENSION,
                      handoff_requests_cleared=len(cleared),
                      boundary="Our own WiFi home server; the call was recorded "
                               "server-side as well as in this transcript.")
    return result


def serve(args: dict | None = None) -> dict:
    """Run the home without the GUI (tests and headless use)."""
    args = args or {}
    home = PhoneHome(
        host=str(args.get("host") or "0.0.0.0"),
        sip_port=int(args.get("sip_port") or DEFAULT_SIP_PORT),
        pair_port=int(args.get("pair_port") or DEFAULT_PAIR_PORT),
        discovery_port=int(args.get("discovery_port") or DISCOVERY_PORT),
        domain=args.get("domain"), inbound_args=args.get("inbound_args")).start()
    try:
        time.sleep(float(args.get("duration_seconds") or 3600))
    finally:
        status = home.status()
        home.stop()
    return {"status": "stopped", **status, "pair_port": home.pair_port}
