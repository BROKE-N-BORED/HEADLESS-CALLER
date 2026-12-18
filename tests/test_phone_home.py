"""The PC side of the phone app, end to end on 127.0.0.1.

Pairing (one-time code -> credentials -> registered phone), a Python mock
carrier (search -> provision -> credentials -> POST /line -> the program
registers on that same line), a profile-driven program -> phone SIP/RTP call
through our server with DTMF, server recording and STT transcript, handoff
callback queue, emergency block, wrong/expired-code refusal, CLI + MCP.
No signup, spending, external call, or real number: the mock number is in
the fictional 555-0100 range and every credential is runtime-generated.
UDP discovery is attempted and reported honestly (this sandbox may block it).
"""
import asyncio, hashlib, json, os, re, secrets, socket, subprocess, sys
import tempfile, threading, time, urllib.error, urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
PY = str(BASE / ".venv" / "bin" / "python")
DATA = Path(tempfile.mkdtemp(prefix="caller-phone-home-"))
os.environ["CALLER_DATA_DIR"] = str(DATA)
for key in list(os.environ):
    if key.startswith(("CALLER_SIP_", "CALLER_WIFI_")):
        os.environ.pop(key)
sys.path.insert(0, str(BASE))
from caller import phone_home, sip_provider  # noqa: E402
from caller.sip_provider import RtpMedia, SipClient, SipConfig  # noqa: E402
from caller.wifi_endpoint import WifiEndpoint  # noqa: E402

ENV = {k: v for k, v in os.environ.items()
       if not k.startswith(("CALLER_SIP_", "CALLER_WIFI_"))}
ENV["CALLER_DATA_DIR"] = str(DATA)


def cli(op, args, ok=True):
    r = subprocess.run([PY, str(BASE / "caller_cli.py"), op],
                       input=json.dumps(args), text=True, capture_output=True,
                       env=ENV, cwd=BASE)
    out = json.loads(r.stdout or "{}")
    if ok:
        assert r.returncode == 0, (op, out, r.stderr)
    return r.returncode, out


def http(method, port, path, payload=None):
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}", method=method,
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


class MockCarrier:
    """Search / provision / credentials, plus a digest SIP registrar so the
    stored line is proven usable, not just stored. 127.0.0.1 only."""
    DOMAIN = "mock-carrier.local"
    NUMBERS = ["+12025550123", "+12025550124"]     # fictional 555-01xx range

    def __init__(self):
        self.username = self.password = self.number = None
        self.nonce, self.auth_ok = secrets.token_hex(12), 0
        self.sock = socket.socket()
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0)); self.sock.listen(5)
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    def search(self, area_code="202"):
        return [n for n in self.NUMBERS if n[2:5] == area_code]

    def provision(self, number):
        assert number in self.NUMBERS and self.number is None
        self.number = number
        self.username = "u" + secrets.token_hex(4)
        self.password = secrets.token_urlsafe(18)
        return {"provider": "mock-carrier", "number": number,
                "sip_host": "127.0.0.1", "sip_port": self.port,
                "transport": "tcp", "domain": self.DOMAIN,
                "username": self.username, "password": self.password,
                "media_transport": "rtp-tcp"}

    def _accept(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    def _serve(self, conn):
        buf = b""
        while True:
            while b"\r\n\r\n" not in buf:
                chunk = conn.recv(65535)
                if not chunk:
                    return
                buf += chunk
            head, buf = buf.split(b"\r\n\r\n", 1)
            lines = head.decode().split("\r\n")
            h = {k.strip().lower(): v.strip() for k, v in
                 (line.split(":", 1) for line in lines[1:] if ":" in line)}
            method = lines[0].split()[0]
            def respond(code, extra=()):
                out = [f"SIP/2.0 {code}", f"Via: {h['via']}", f"From: {h['from']}",
                       f"To: {h['to']}", f"Call-ID: {h['call-id']}",
                       f"CSeq: {h['cseq']}", *extra, "Content-Length: 0"]
                conn.sendall(("\r\n".join(out) + "\r\n\r\n").encode())
            if method == "REGISTER" and "authorization" not in h:
                respond("401 Unauthorized", [
                    f'WWW-Authenticate: Digest realm="{self.DOMAIN}", '
                    f'nonce="{self.nonce}", qop="auth", algorithm=MD5'])
            elif method == "REGISTER":
                p = {k.lower(): (q or v) for k, q, v in re.findall(
                    r'(\w+)\s*=\s*(?:"([^"]*)"|([^,\s]+))', h["authorization"])}
                ha1 = hashlib.md5(
                    f"{self.username}:{self.DOMAIN}:{self.password}".encode()).hexdigest()
                ha2 = hashlib.md5(f"REGISTER:{p['uri']}".encode()).hexdigest()
                want = hashlib.md5(f"{ha1}:{self.nonce}:{p['nc']}:{p['cnonce']}"
                                   f":auth:{ha2}".encode()).hexdigest()
                assert p["username"] == self.username and p["response"] == want
                self.auth_ok += 1
                respond("200 OK")
            else:
                respond("405 Method Not Allowed")


async def mcp_test():
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    params = StdioServerParameters(command=PY, args=[str(BASE / "caller_mcp.py")],
                                   cwd=str(BASE), env=ENV)
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as s:
            await s.initialize()
            tools = [t.name for t in (await s.list_tools()).tools]
            def parse(r):
                return (getattr(r, "structured_content", None)
                        or getattr(r, "structuredContent", None)
                        or json.loads(r.content[0].text))
            return tools, parse(await s.call_tool("phone_status", {})), \
                parse(await s.call_tool("line_status", {}))


def main():
    voice = str(BASE / "models/en_US-lessac-medium.onnx")
    home = phone_home.PhoneHome(host="127.0.0.1", sip_port=0, pair_port=0,
                                discovery_port=0).start()
    try:
        # --- setup + presence: extensions made themselves, program online
        status, body = http("GET", home.pair_port, "/status")
        assert status == 200 and set(body) == {
            "program_online", "phone_online", "number", "domain", "sip_port"}, body
        assert body["program_online"] is True and body["phone_online"] is False
        assert body["number"] is None and body["sip_port"] == home.sip_port
        assert {"phone", "program"} <= set(home.sip.accounts["extensions"])
        assert (DATA / "phone-home.json").stat().st_mode & 0o777 == 0o600
        assert (DATA / "wifi-accounts.json").stat().st_mode & 0o777 == 0o600

        # --- pairing: code from a separate CLI process, wrong code refused
        _, made = cli("phone_pair_code", {})
        assert re.match(r"^\d{6}$", made["code"]) and made["server_running"]
        assert made["qr_payload"] == {
            "type": "headless-caller-pair", "host": "127.0.0.1",
            "sip_port": home.sip_port, "pair_port": home.pair_port,
            "domain": home.domain, "code": made["code"]}
        wrong = f"{(int(made['code']) + 1) % 1_000_000:06d}"
        code, _ = http("POST", home.pair_port, "/pair",
                       {"code": wrong, "device_name": "Test phone"})
        assert code == 403
        code, paired = http("POST", home.pair_port, "/pair",
                            {"code": made["code"], "device_name": "Test phone"})
        assert code == 200, paired
        assert set(paired) == {"extension", "password", "domain", "sip_port",
                               "program_extension", "pair_token"}
        assert paired["extension"] == "phone" and paired["program_extension"] == "program"
        code, _ = http("POST", home.pair_port, "/pair",
                       {"code": made["code"], "device_name": "Again"})
        assert code == 403, "pairing code must be one-time"
        for secret in (paired["password"], paired["pair_token"]):
            assert secret not in (DATA / "wifi-accounts.json").read_text()
            assert secret not in (DATA / "phone-home.json").read_text()

        phone = WifiEndpoint("127.0.0.1", home.sip_port, home.domain, "phone",
                             timeout=180, password=paired["password"])
        phone.register(3600)
        assert http("GET", home.pair_port, "/status")[1]["phone_online"] is True

        # --- mock carrier: search -> provision -> /line -> program uses it
        carrier = MockCarrier()
        line = carrier.provision(carrier.search("202")[0])
        code, _ = http("POST", home.pair_port, "/line", line)
        assert code == 401, "line config needs the pair token"
        code, stored = http("POST", home.pair_port, "/line",
                            {**line, "pair_token": paired["pair_token"]})
        assert code == 200 and stored["number"] == line["number"], stored
        assert (DATA / "sip-line.json").stat().st_mode & 0o777 == 0o600
        cfg = sip_provider.load_config()        # no env config: the stored line
        assert (cfg.host, cfg.port, cfg.username) == (
            "127.0.0.1", carrier.port, carrier.username)
        registered = sip_provider.provider_register(
            {"expires_seconds": 60, "timeout_seconds": 5})
        assert registered["status"] == "registered" and carrier.auth_ok == 1
        _, shown = cli("line_status", {})
        assert shown["configured"] and shown["number"] == line["number"]
        assert carrier.password not in json.dumps(shown)
        assert carrier.username not in json.dumps(shown)
        assert http("GET", home.pair_port, "/status")[1]["number"] == line["number"]

        # --- handoff v1: queued callback, honestly not a live transfer
        code, queued = http("POST", home.pair_port, "/handoff", {
            "pair_token": paired["pair_token"], "action": "request_program_call"})
        assert code == 200 and queued["status"] == "queued"
        assert queued["live_call_transferred"] is False
        _, state = cli("phone_status", {})
        assert len(state["pending_handoffs"]) == 1 and state["phone_online"]

        # --- program rings the phone, profile-driven, through our server
        template = json.loads((BASE / "templates/auto-shop.json").read_text())
        cli("profile_create", {"profile": dict(
            template, id="test-phone-home", name="Synthetic phone-home test",
            questions=["What is the initial diagnostic fee?"])})
        outcome = {}
        def answer():
            try:
                outcome["phone"] = phone.answer_scripted(
                    ["Phone test shop, how can I help?", "Sure, go ahead.",
                     "The initial diagnostic fee is one hundred fifty dollars."],
                    voice, listen_timeout=60, silence=0.8, maximum=30)
            except Exception as e:
                outcome["error"] = repr(e)
        thread = threading.Thread(target=answer, daemon=True); thread.start()
        _, result = cli("phone_call", {
            "profile_id": "test-phone-home",
            "brief": {"caller_name": "Alex Example",     # no destination: the phone
                      "context_summary": "It is about a synthetic sedan with timing codes.",
                      "context": {"vehicle": "synthetic sedan", "problem": "timing codes"}},
            "engine": "scripted", "voice": voice, "stt_model": "tiny.en",
            "pace_audio": False, "dtmf_digits": "1", "timeout_seconds": 180,
            "listen_timeout_seconds": 60, "call_id": "phone-home-call"})
        thread.join(timeout=20)
        for _ in range(50):
            if home.sip.calls and home.sip.calls[0].get("result"):
                break
            time.sleep(0.1)
        assert result["status"] == "completed" and result["mode"] == "phone-home", result
        assert "error" not in outcome, outcome
        assert outcome["phone"]["rtp_sent"] > 100 and outcome["phone"]["rtp_received"] > 100
        assert outcome["phone"]["dtmf_events"] == [1], outcome["phone"]
        recorded = home.sip.calls[0]["result"]
        assert recorded["packets_by_extension"]["program"] > 100
        assert recorded["packets_by_extension"]["phone"] > 100
        assert Path(recorded["audio_path"]).stat().st_size > 10000
        assert any("fifty" in (a or "").lower() or "150" in (a or "")
                   for a in result["answers_collected"]), result["answers_collected"]
        spoken = " ".join(t["spoken"] or "" for t in result["turns"])
        assert "AI assistant" in spoken and "recorded" in spoken
        assert result["handoff_requests_cleared"] == 1
        for secret in (paired["password"], paired["pair_token"], carrier.password):
            assert secret not in Path(result["transcript_path"]).read_text()
        for _ in range(50):                 # presence returns after the call
            if http("GET", home.pair_port, "/status")[1]["program_online"]:
                break
            time.sleep(0.1)
        assert http("GET", home.pair_port, "/status")[1]["program_online"] is True

        # --- emergency: refused by phone_call and by the server itself
        code, refused = cli("phone_call", {
            "profile_id": "test-phone-home",
            "brief": {"destination": "911", "caller_name": "Alex Example",
                      "context_summary": "x",
                      "context": {"vehicle": "x", "problem": "y"}},
            "engine": "scripted", "voice": voice, "stt_model": "tiny.en"}, ok=False)
        assert code == 1 and "emergency" in refused["error"], refused
        direct = SipClient(SipConfig(
            host="127.0.0.1", port=home.sip_port, transport="tcp",
            domain=home.domain, username="phone", password=paired["password"],
            media_transport="rtp-tcp"), timeout=10)
        direct.register(60)
        media = RtpMedia(direct.cfg, direct.local_ip)
        try:
            direct.invite(f"sip:911@{home.domain}", media.sdp(direct.local_ip))
            raise AssertionError("server allowed an emergency INVITE")
        except RuntimeError as e:
            assert "403" in str(e), e
        finally:
            media.close(); direct.close()

        # --- rate limit: five wrong codes kill the code, even the right one
        fresh = home.make_pair_code()
        wrong = f"{(int(fresh['code']) + 1) % 1_000_000:06d}"
        codes = [http("POST", home.pair_port, "/pair", {"code": wrong})[0]
                 for _ in range(5)]
        assert codes[:4] == [403] * 4 and codes[4] == 429, codes
        assert http("POST", home.pair_port, "/pair",
                    {"code": fresh["code"]})[0] == 403

        # --- discovery: proven if UDP is allowed here, said plainly if not
        discovery = {"proven": False, "listener_error": home.discovery_error}
        try:
            probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            probe.settimeout(2)
            probe.sendto(b"HEADLESS-CALLER-DISCOVER",
                         ("127.0.0.1", home.discovery_port))
            reply = json.loads(probe.recvfrom(2048)[0])
            assert reply == {"host": "127.0.0.1", "sip_port": home.sip_port,
                             "pair_port": home.pair_port, "domain": home.domain}
            discovery = {"proven": True, "reply": reply}
        except OSError as e:
            discovery["probe_error"] = f"{type(e).__name__}: {e}"

        tools, mcp_status, mcp_line = asyncio.run(mcp_test())
        assert {"phone_status", "phone_pair_code", "phone_call",
                "phone_home_serve", "line_status"} <= set(tools)
        assert mcp_status["phone_paired"] and mcp_line["number"] == line["number"]
        assert carrier.password not in json.dumps([mcp_status, mcp_line])

        import headless_caller_gui as gui   # imports clean; no window in tests
        print(json.dumps({
            "ports": {"sip": home.sip_port, "pair": home.pair_port,
                      "discovery": home.discovery_port},
            "pairing": "code -> credentials -> registered phone; wrong, reused "
                       "and rate-limited codes refused",
            "mock_carrier": {"number": line["number"], "digest_registrations": 1,
                             "line_status": shown},
            "call": {k: result[k] for k in
                     ("status", "mode", "rtp_packets_sent", "rtp_packets_received",
                      "dtmf_packets", "duration_seconds", "answers_collected",
                      "handoff_requests_cleared")},
            "phone_endpoint": outcome["phone"],
            "server_recording": {k: recorded[k] for k in
                                 ("caller_extension", "callee_extension",
                                  "rtp_packets_recorded", "packets_by_extension",
                                  "duration_seconds")},
            "discovery": discovery, "mcp_tools": len(tools),
            "qr_library_available": gui.qr_matrix("x") is not None,
        }, indent=2))
    finally:
        home.stop()


if __name__ == "__main__":
    main()
