"""Our own WiFi-calling system, end to end on 127.0.0.1.

Extensions are created with runtime-generated passwords (HA1 only stored),
a softphone endpoint registers extension 200, the AI caller registers
extension 100 and calls 200 through our SIP server, real RTP/PCMU audio
flows through the server media relay, and both the server WAV and the AI
transcript are checked. No external call, signup, or real number.
"""
import asyncio, json, os, secrets, subprocess, sys, threading, time
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
PY = str(BASE / ".venv" / "bin" / "python")
DATA = BASE / "test-data-wifi"
os.environ["CALLER_DATA_DIR"] = str(DATA)
sys.path.insert(0, str(BASE))
from caller import core, wifi_server  # noqa: E402
from caller.wifi_endpoint import WifiEndpoint  # noqa: E402

DOMAIN = "wifi.local"
PW100, PW200 = secrets.token_hex(16), secrets.token_hex(16)


def cli(op, args, env):
    r = subprocess.run([PY, str(BASE / "caller_cli.py"), op], input=json.dumps(args),
                       text=True, capture_output=True, env=env, cwd=BASE)
    out = json.loads(r.stdout)
    assert r.returncode == 0, (op, out, r.stderr)
    return out


async def mcp_tools(env):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    params = StdioServerParameters(command=PY, args=[str(BASE / "caller_mcp.py")],
                                   cwd=str(BASE), env=env)
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as s:
            await s.initialize()
            tools = [t.name for t in (await s.list_tools()).tools]
            r = await s.call_tool("wifi_server_status", {})
            status = getattr(r, "structured_content", None) or json.loads(r.content[0].text)
            return tools, status


def main():
    voice = str(BASE / "models/en_US-lessac-medium.onnx")
    if (DATA / "wifi-accounts.json").exists():
        (DATA / "wifi-accounts.json").unlink()
    for ext, pw, name in (("100", PW100, "AI caller"), ("200", PW200, "Test endpoint")):
        os.environ["CALLER_WIFI_NEW_PASSWORD"] = pw
        made = wifi_server.extension_create(
            {"extension": ext, "domain": DOMAIN, "display_name": name})
        assert made["password_stored"] is False
    accounts = (DATA / "wifi-accounts.json").read_text()
    assert PW100 not in accounts and PW200 not in accounts
    assert (DATA / "wifi-accounts.json").stat().st_mode & 0o777 == 0o600

    server = wifi_server.WifiSipServer("127.0.0.1", 0, DOMAIN).start()
    os.environ["CALLER_WIFI_ENDPOINT_PASSWORD"] = PW200
    endpoint = WifiEndpoint("127.0.0.1", server.port, DOMAIN, "200", timeout=180)
    endpoint.register(3600)
    assert "200" in server.registered
    outcome = {}
    def answer():
        try:
            outcome["endpoint"] = endpoint.answer_scripted(
                ["WiFi test shop, how can I help?", "Sure, go ahead.",
                 "The initial diagnostic fee is one hundred fifty dollars."],
                voice, listen_timeout=60, silence=0.8, maximum=30)
        except Exception as e:  # surfaced by the assertions below
            outcome["error"] = repr(e)
    thread = threading.Thread(target=answer, daemon=True); thread.start()

    env = {**os.environ, "CALLER_DATA_DIR": str(DATA),
           "CALLER_SIP_HOST": "127.0.0.1", "CALLER_SIP_PORT": str(server.port),
           "CALLER_SIP_TRANSPORT": "tcp", "CALLER_SIP_DOMAIN": DOMAIN,
           "CALLER_SIP_USERNAME": "100", "CALLER_SIP_PASSWORD": PW100,
           "CALLER_SIP_MEDIA_TRANSPORT": "rtp-tcp"}
    env.pop("CALLER_SIP_CONFIG", None)
    template = json.loads((BASE / "templates/auto-shop.json").read_text())
    profile = dict(template, id="test-wifi", name="Synthetic WiFi test",
                   questions=["What is the initial diagnostic fee?"])
    subprocess.run([PY, str(BASE / "caller_cli.py"), "profile_delete"],
                   input=json.dumps({"id": "test-wifi"}), text=True,
                   capture_output=True, env=env, cwd=BASE)
    cli("profile_create", {"profile": profile}, env)
    assert cli("wifi_extension_list", {}, env)["extensions"][0]["extension"] == "100"

    result = cli("sip_provider_call", {
        "profile_id": "test-wifi",
        "brief": {"destination": "sip:200@wifi.local", "caller_name": "Alex Example",
                  "context_summary": "It is about a synthetic sedan with timing codes.",
                  "context": {"vehicle": "synthetic sedan", "problem": "timing codes"}},
        "engine": "scripted", "voice": voice, "stt_model": "tiny.en",
        "register_first": True, "expires_seconds": 3600, "pace_audio": False,
        "dtmf_digits": "", "timeout_seconds": 180, "listen_timeout_seconds": 60,
        "silence_seconds": 0.8, "max_listen_seconds": 30, "call_id": "wifi-extension-call",
        "lawful_account_confirmed": True, "destination_authorized": True}, env)
    thread.join(timeout=20)
    for _ in range(50):
        if server.calls and server.calls[0].get("result"): break
        time.sleep(0.1)
    tools, status = asyncio.run(mcp_tools(env))
    server.stop(); endpoint.close()

    assert result["status"] == "completed", result
    assert "error" not in outcome, outcome
    assert outcome["endpoint"]["rtp_sent"] > 100 and outcome["endpoint"]["rtp_received"] > 100
    recorded = server.calls[0]["result"]
    assert recorded["packets_by_extension"]["100"] > 100
    assert recorded["packets_by_extension"]["200"] > 100
    assert Path(recorded["audio_path"]).stat().st_size > 10000
    assert any("fifty" in (a or "").lower() or "150" in (a or "")
               for a in result["answers_collected"]), result["answers_collected"]
    assert {"wifi_extension_create", "wifi_extension_list", "wifi_server_status",
            "wifi_server_serve"} <= set(tools)
    assert PW100 not in Path(result["transcript_path"]).read_text()
    print(json.dumps({"server_port": server.port, "registered_proven": ["100", "200"],
                      "endpoint": outcome["endpoint"], "server_recording": recorded,
                      "ai_call": {k: result[k] for k in
                                  ("status", "sip_messages", "rtp_packets_sent",
                                   "rtp_packets_received", "audio_path", "transcript_path",
                                   "duration_seconds", "answers_collected")},
                      "mcp_tools": len(tools), "mcp_status": status}, indent=2))


if __name__ == "__main__":
    main()
