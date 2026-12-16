"""End-to-end WiFi SIP provider mode against a local mock registrar/provider.

127.0.0.1 only, synthetic profile/destination, runtime-generated account
credentials passed by environment only. No signup, real account, external or
PSTN call. Proves REGISTER digest auth, INVITE 407 digest auth, ACK/BYE,
RTP PCMU over TCP, RFC 4733 DTMF, CLI JSON and MCP.
"""
import asyncio, audioop, hashlib, json, os, re, secrets, socket, struct, subprocess, sys, tempfile, threading
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
PY = str(BASE / ".venv" / "bin" / "python")
sys.path.insert(0, str(BASE))
from caller import core  # noqa: E402

USERNAME = "u" + secrets.token_hex(4)          # runtime only, never a fixture
PASSWORD = secrets.token_hex(16)               # runtime only, never printed
REALM, NONCE = "mock.local", secrets.token_hex(12)


def params(text):
    return {k.lower(): (q if q != "" else v) for k, q, v in
            re.findall(r'(\w+)\s*=\s*(?:"([^"]*)"|([^,\s]+))', text)}


class MockProvider:
    def __init__(self, replies):
        self.replies, self.events, self.dtmf = replies, [], []
        self.rtp_received = self.rtp_sent = self.auth_ok = 0
        self.sock = socket.socket(); self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0)); self.sock.listen(5)
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self):
        while True:
            try: conn, _ = self.sock.accept()
            except OSError: return
            threading.Thread(target=self._serve, args=(conn,), daemon=True).start()

    @staticmethod
    def _read(conn, buf):
        while b"\r\n\r\n" not in buf:
            chunk = conn.recv(65535)
            if not chunk: return None, buf
            buf += chunk
        head, rest = buf.split(b"\r\n\r\n", 1)
        m = re.search(rb"(?im)^Content-Length:\s*(\d+)", head)
        n = int(m.group(1)) if m else 0
        while len(rest) < n: rest += conn.recv(65535)
        return (head + b"\r\n\r\n" + rest[:n]).decode(), rest[n:]

    def _verify(self, header, method):
        p = params(header)
        ha1 = hashlib.md5(f"{USERNAME}:{REALM}:{PASSWORD}".encode()).hexdigest()
        ha2 = hashlib.md5(f"{method}:{p['uri']}".encode()).hexdigest()
        want = hashlib.md5(
            f"{ha1}:{NONCE}:{p['nc']}:{p['cnonce']}:auth:{ha2}".encode()).hexdigest()
        assert p["username"] == USERNAME and p["response"] == want, f"bad digest for {method}"
        self.auth_ok += 1

    def _serve(self, conn):
        buf = b""
        while True:
            raw, buf = self._read(conn, buf)
            if raw is None: return
            head, _, body = raw.partition("\r\n\r\n")
            lines = head.split("\r\n")
            h = {}
            for line in lines[1:]:
                if ":" in line:
                    k, v = line.split(":", 1); h[k.strip().lower()] = v.strip()
            method, uri = lines[0].split()[:2]
            self.events.append(method)
            if method == "ACK":
                continue
            def respond(code, extra=(), sdp=""):
                to = h["to"] if ";tag=" in h["to"] else h["to"] + ";tag=mock1"
                out = [f"SIP/2.0 {code}", f"Via: {h['via']}", f"From: {h['from']}",
                       f"To: {to}", f"Call-ID: {h['call-id']}", f"CSeq: {h['cseq']}",
                       *extra]
                if sdp: out.append("Content-Type: application/sdp")
                out.append(f"Content-Length: {len(sdp.encode())}")
                conn.sendall(("\r\n".join(out) + "\r\n\r\n" + sdp).encode())
            challenge = f'Digest realm="{REALM}", nonce="{NONCE}", qop="auth", algorithm=MD5'
            if method == "REGISTER" and "authorization" not in h:
                respond("401 Unauthorized", [f"WWW-Authenticate: {challenge}"])
            elif method == "REGISTER":
                self._verify(h["authorization"], method); respond("200 OK")
            elif method == "INVITE" and "proxy-authorization" not in h:
                respond("407 Proxy Authentication Required", [f"Proxy-Authenticate: {challenge}"])
            elif method == "INVITE":
                self._verify(h["proxy-authorization"], method)
                assert "PCMU/8000" in body and "telephone-event" in body
                media_port = int(re.search(r"(?m)^m=audio (\d+)", body).group(1))
                media = socket.create_connection(("127.0.0.1", media_port), timeout=5)
                threading.Thread(target=self._media, args=(media,), daemon=True).start()
                sdp = ("v=0\r\no=- 1 1 IN IP4 127.0.0.1\r\ns=mock\r\nc=IN IP4 127.0.0.1\r\n"
                       f"t=0 0\r\nm=audio {media.getsockname()[1]} TCP/RTP/AVP 0 101\r\n"
                       "a=rtpmap:0 PCMU/8000\r\na=rtpmap:101 telephone-event/8000\r\n")
                respond("200 OK", ["Contact: <sip:mock-shop@127.0.0.1>"], sdp)
            elif method == "BYE":
                respond("200 OK")
            else:
                respond("405 Method Not Allowed")

    def _media(self, conn):
        seq, ts, buf, replies = 7000, 0, b"", list(self.replies)
        def send_pcm(pcm):
            nonlocal seq, ts
            mulaw = audioop.lin2ulaw(pcm, 2)
            for i in range(0, len(mulaw), 160):
                payload = mulaw[i:i + 160]
                packet = struct.pack("!BBHII", 0x80, 0, seq & 0xFFFF, ts, 0xBEEF) + payload
                conn.sendall(struct.pack("!H", len(packet)) + packet)
                seq += 1; ts += len(payload); self.rtp_sent += 1
        send_pcm(replies.pop(0))                       # greeting
        speech = False
        conn.settimeout(0.4)
        while True:
            try:
                while len(buf) < 2:
                    chunk = conn.recv(65535)
                    if not chunk: return
                    buf += chunk
                n = struct.unpack("!H", buf[:2])[0]
                while len(buf) < 2 + n: buf += conn.recv(65535)
                packet, buf = buf[2:2 + n], buf[2 + n:]
            except (socket.timeout, TimeoutError):
                if speech and replies: send_pcm(replies.pop(0))
                speech = False; continue
            except OSError:
                return
            if (packet[1] & 0x7F) == 101:
                if packet[12] not in self.dtmf: self.dtmf.append(packet[12])
            elif (packet[1] & 0x7F) == 0:
                speech = True; self.rtp_received += 1


def cli(op, args, env, ok=True):
    r = subprocess.run([PY, str(BASE / "caller_cli.py"), op], input=json.dumps(args).encode(),
                       capture_output=True, cwd=BASE, env=env)
    assert PASSWORD not in r.stdout.decode() + r.stderr.decode()
    out = json.loads(r.stdout or b"{}")
    if ok: assert r.returncode == 0, (op, out, r.stderr.decode())
    return out


async def mcp_test(env):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    params_ = StdioServerParameters(command=PY, args=[str(BASE / "caller_mcp.py")],
                                     cwd=str(BASE), env=env)
    async with stdio_client(params_) as (read, write):
        async with ClientSession(read, write) as s:
            await s.initialize()
            tools = [t.name for t in (await s.list_tools()).tools]
            assert {"sip_provider_status", "sip_provider_register", "sip_provider_call"} <= set(tools)
            def parse(r):
                return r.structuredContent if getattr(r, "structuredContent", None) \
                    else json.loads(r.content[0].text)
            status = parse(await s.call_tool("sip_provider_status", {}))
            reg = parse(await s.call_tool("sip_provider_register",
                        {"args": {"expires_seconds": 60, "timeout_seconds": 5}}))
            assert status["configured"] and PASSWORD not in json.dumps(status)
            assert reg["status"] == "registered" and PASSWORD not in json.dumps(reg)
            return {"tools": len(tools), "status": status, "register": reg["response"]}


def main():
    voice = str(BASE / "models/en_US-lessac-medium.onnx")
    with tempfile.TemporaryDirectory() as td:
        replies = [core._tts_pcm8k(t, voice, Path(td)) for t in (
            "Mock Auto Shop, how can I help?", "Sure, go ahead.",
            "The initial diagnostic fee is one hundred fifty dollars.")]
    mock = MockProvider(replies)
    env = {**os.environ, "CALLER_SIP_HOST": "127.0.0.1", "CALLER_SIP_PORT": str(mock.port),
           "CALLER_SIP_TRANSPORT": "tcp", "CALLER_SIP_DOMAIN": "mock.local",
           "CALLER_SIP_USERNAME": USERNAME, "CALLER_SIP_PASSWORD": PASSWORD,
           "CALLER_SIP_MEDIA_TRANSPORT": "rtp-tcp"}
    env.pop("CALLER_SIP_CONFIG", None)

    template = json.loads((BASE / "templates/auto-shop.json").read_text())
    profile = dict(template, id="test-sip-provider", name="Synthetic SIP provider test",
                   questions=["What is the initial diagnostic fee?"])
    bad = json.loads(json.dumps(profile)); bad["contact"]["password"] = "x"
    assert not cli("profile_validate", {"profile": bad}, env)["valid"]
    assert cli("destination_check", {"destination": "sip:911@mock.local", "mode": "sip-provider"},
               env)["allowed"] is False
    cli("profile_delete", {"id": "test-sip-provider"}, env, ok=False)
    cli("profile_create", {"profile": profile}, env)

    mcp = asyncio.run(mcp_test(env))                   # REGISTER via MCP first
    result = cli("sip_provider_call", {
        "profile_id": "test-sip-provider",
        "brief": {"destination": "sip:mock-shop@mock.local", "caller_name": "Alex Example",
                  "context_summary": "It is about a synthetic sedan with timing codes.",
                  "context": {"vehicle": "synthetic sedan", "problem": "timing codes"}},
        "engine": "scripted", "voice": voice, "stt_model": "tiny.en",
        "register_first": True, "expires_seconds": 60, "pace_audio": False,
        "dtmf_digits": "1", "timeout_seconds": 30, "listen_timeout_seconds": 60,
        "silence_seconds": 0.7, "max_listen_seconds": 20, "call_id": "mock-sip-provider",
        "lawful_account_confirmed": True, "destination_authorized": True}, env)
    assert result["status"] == "completed", result
    assert mock.auth_ok == 3, mock.auth_ok             # MCP REGISTER + call REGISTER + INVITE
    assert mock.dtmf == [1] and mock.rtp_received > 100 and mock.rtp_sent > 100
    assert result["dtmf_packets"] == 7 and result["rtp_packets_received"] > 100
    assert any("fifty" in (a or "").lower() or "150" in (a or "")
               for a in result["answers_collected"]), result["answers_collected"]
    for p in (Path(result["transcript_path"]), BASE / "profiles/test-sip-provider.json"):
        assert PASSWORD not in p.read_text() and USERNAME not in p.read_text()
    print(json.dumps({"mock": {"events": mock.events, "auth_verified": mock.auth_ok,
                               "dtmf_events": mock.dtmf, "rtp_received": mock.rtp_received,
                               "rtp_sent": mock.rtp_sent},
                      "mcp": mcp,
                      "call": {k: result[k] for k in
                               ("status", "mode", "provider", "sip_messages", "rtp_packets_sent",
                                "rtp_packets_received", "dtmf_packets", "audio_path",
                                "transcript_path", "duration_seconds", "answers_collected")}},
                     indent=2))


if __name__ == "__main__":
    main()
