"""Dynamic conversation proof on 127.0.0.1 only.

Real RTP audio and STT decide every live turn: WiFi outbound with a source
question back, WiFi inbound with missing context, busy, price refusal,
hold/relay answered through the CLI tool, hold timeout, and a mock online
lookup.  Synthetic people/businesses; no external call or web dependency.
"""
import json, os, secrets, shutil, subprocess, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

BASE = Path(__file__).resolve().parent.parent
PY = str(BASE / ".venv" / "bin" / "python")
DATA = BASE / "test-data-dynamic"
VOICE = str(BASE / "models/en_US-lessac-medium.onnx")
os.environ["CALLER_DATA_DIR"] = str(DATA)
sys.path.insert(0, str(BASE))
from caller import core, wifi_server  # noqa: E402
from caller.conversation import ConversationEngine, sanitise_public_query  # noqa: E402
from caller.wifi_endpoint import WifiEndpoint  # noqa: E402


def cli(op, args, env=None):
    r = subprocess.run([PY, str(BASE / "caller_cli.py"), op],
                       input=json.dumps(args), text=True, capture_output=True,
                       cwd=BASE, env=env or os.environ)
    out = json.loads(r.stdout or "{}")
    assert r.returncode == 0, (op, out, r.stderr)
    return out


def ai_turns(result):
    return [t for t in result["turns"] if t.get("role") == "ai" and t.get("spoken")]


def actions(result):
    return [t.get("action") for t in ai_turns(result)]


def make_profiles():
    template = json.loads((BASE / "templates/auto-shop.json").read_text())
    outbound = json.loads(json.dumps(template))
    outbound.update(id="dynamic-auto", name="Synthetic dynamic auto")
    outbound["conversation"]["online_lookup"]["enabled"] = True
    core.profile_create(outbound)
    core.attachment_add({"id": "dynamic-auto", "name": "diagnostic-report.md",
        "shareable": True, "content_text":
        "Trouble codes: P0018, P0019 and P0300.\n"
        "Mileage: 98,500 miles.\nCatalyst monitor was not ready."})
    core.attachment_add({"id": "dynamic-auto", "name": "private.txt",
        "shareable": False, "content_text": "PRIVATE-DYNAMIC-SECRET"})

    inbound = json.loads(json.dumps(template))
    inbound.update(id="dynamic-shop", name="Example Auto Body")
    core.profile_create(inbound)
    core.attachment_add({"id": "dynamic-shop", "name": "shop-info.md",
        "shareable": True, "content_text":
        "Initial diagnostic fee is 150 dollars.\nOil service starts at 75 dollars."})
    return template


OUT_BRIEF = {"destination": "internal-test", "caller_name": "Alex Example",
             "assistant_name": "Riley", "time_of_day": "morning",
             "context_summary": "It's about a 2017 Nissan Pathfinder that failed emissions yesterday.",
             "context": {"vehicle": "2017 Nissan Pathfinder", "problem": "failed emissions"}}


def internal(test_id, replies, **extra):
    args = {"profile_id": "dynamic-auto", "purpose_type": "pricing_inquiry",
            "brief": dict(OUT_BRIEF), "engine": "dynamic", "voice": VOICE,
            "stt_model": "tiny.en", "test_id": test_id,
            "simulated_replies": replies, **extra}
    return core.run_internal_test(args)


def unit_checks(template):
    bad = json.loads(json.dumps(template)); bad["disclosure"] = "off"
    assert not core.validate_profile(bad)["valid"]
    prepared = core.prepare_call({"profile_id": "dynamic-auto",
                                  "purpose_type": "pricing_inquiry",
                                  "brief": dict(OUT_BRIEF)})
    assert "PRIVATE-DYNAMIC-SECRET" not in json.dumps(prepared)
    query = sanitise_public_query(
        "When does the Delaware waiver threshold change for Alex Example and the 2017 Nissan Pathfinder?",
        prepared)
    assert "Alex" not in query and "Pathfinder" not in query and "2017" not in query, query

    e = ConversationEngine(prepared)
    assert e.start() is None  # outbound waits
    assert "AI assistant" in e.respond("Example Auto.")["text"]
    identity = e.respond("Who is this? Are you a real person?")
    assert "AI assistant" in identity["text"] and "recorded" in identity["text"]

    menu = ConversationEngine(prepared)
    assert menu.respond("For service, press one. For sales, press two.")["action"] == "menu"
    vm = ConversationEngine(prepared)
    assert vm.respond("Please leave a message after the tone.")["done"]
    sched = ConversationEngine(prepared)
    sched.respond("Example Auto."); sched.respond("Fine, go ahead.")
    turn = sched.respond("We have an opening tomorrow morning.")
    assert "won't lock anything in" in turn["text"]
    return {"sanitised_query": query, "identity": identity["text"]}


def wifi_calls():
    domain = "wifi.local"
    passwords = {ext: secrets.token_hex(16) for ext in ("100", "200", "300", "400")}
    for ext, pw in passwords.items():
        os.environ["CALLER_WIFI_NEW_PASSWORD"] = pw
        wifi_server.extension_create({"extension": ext, "domain": domain,
                                      "display_name": f"Dynamic {ext}"})
    server = wifi_server.WifiSipServer("127.0.0.1", 0, domain).start()
    outcome = {}
    try:
        os.environ["CALLER_WIFI_ENDPOINT_PASSWORD"] = passwords["200"]
        shop = WifiEndpoint("127.0.0.1", server.port, domain, "200", timeout=90)
        shop.register(3600)
        def answer_shop():
            try:
                outcome["shop"] = shop.answer_scripted([
                    "Good morning, Example Auto, how can I help?",
                    "I'm doing good. What can I do for you?",
                    "What trouble codes were in the report?",
                    "We start with a scan and timing data check.",
                    "The initial fee is 150 dollars, and half is credited toward the repair."],
                    VOICE, listen_timeout=60, silence=0.8, maximum=30)
            except Exception as e:
                outcome["shop_error"] = repr(e)
        thread = threading.Thread(target=answer_shop, daemon=True); thread.start()
        env = {**os.environ, "CALLER_DATA_DIR": str(DATA),
               "CALLER_SIP_HOST": "127.0.0.1", "CALLER_SIP_PORT": str(server.port),
               "CALLER_SIP_TRANSPORT": "tcp", "CALLER_SIP_DOMAIN": domain,
               "CALLER_SIP_USERNAME": "100", "CALLER_SIP_PASSWORD": passwords["100"],
               "CALLER_SIP_MEDIA_TRANSPORT": "rtp-tcp"}
        env.pop("CALLER_SIP_CONFIG", None)
        outbound = cli("sip_provider_call", {
            "profile_id": "dynamic-auto", "purpose_type": "pricing_inquiry",
            "brief": {**OUT_BRIEF, "destination": "sip:200@wifi.local"},
            "engine": "dynamic", "voice": VOICE, "stt_model": "tiny.en",
            "register_first": True, "expires_seconds": 3600, "pace_audio": False,
            "dtmf_digits": "", "timeout_seconds": 60, "listen_timeout_seconds": 60,
            "silence_seconds": 0.8, "max_listen_seconds": 30,
            "call_id": "dynamic-outbound-auto-shop",
            "lawful_account_confirmed": True, "destination_authorized": True}, env)
        thread.join(timeout=20)

        os.environ["CALLER_WIFI_ENDPOINT_PASSWORD"] = passwords["300"]
        ai_shop = WifiEndpoint("127.0.0.1", server.port, domain, "300", timeout=90)
        ai_shop.register(3600)
        def answer_ai():
            try:
                outcome["inbound"] = ai_shop.answer_conversation({
                    "profile_id": "dynamic-shop", "purpose_type": "pricing_inquiry",
                    "brief": {"destination": "internal-test",
                              "caller_name": "Alex Example", "assistant_name": "Riley",
                              "business_name": "Example Auto Body",
                              "time_of_day": "morning"},
                    "engine": "dynamic", "voice": VOICE, "stt_model": "tiny.en",
                    "call_id": "dynamic-inbound-auto-shop"},
                    listen_timeout=60, silence=0.8, maximum=30)
            except Exception as e:
                outcome["inbound_error"] = repr(e)
        thread = threading.Thread(target=answer_ai, daemon=True); thread.start()
        time.sleep(0.3)
        os.environ["CALLER_WIFI_ENDPOINT_PASSWORD"] = passwords["400"]
        caller = WifiEndpoint("127.0.0.1", server.port, domain, "400", timeout=90)
        simulated = caller.call_scripted("sip:300@wifi.local", [
            "I need diagnostic prices.",
            "It's a 2017 Nissan Pathfinder.",
            "It failed emissions yesterday.",
            "Thanks, that's all."], VOICE, listen_timeout=60, silence=0.8, maximum=30)
        thread.join(timeout=20)
        for _ in range(50):
            if len(server.calls) >= 2 and all(c.get("result") for c in server.calls):
                break
            time.sleep(0.1)
        shop.close(); ai_shop.close(); caller.close()
    finally:
        recordings = [c.get("result") for c in server.calls]
        server.stop()
    assert "shop_error" not in outcome and "inbound_error" not in outcome, outcome
    return outbound, outcome["inbound"], simulated, recordings


def hold_answered():
    supplied = {}
    def answerer():
        deadline = time.time() + 240
        while time.time() < deadline:
            pending = cli("hold_question_list", {"status": "pending"})["questions"]
            if pending:
                supplied["relayed"] = pending[-1]
                time.sleep(1.5)  # long enough for hold audio + a check-in
                supplied["answer"] = cli("hold_question_answer", {
                    "id": pending[-1]["id"],
                    "answer": "Yes, he can leave it overnight."})
                return
            time.sleep(0.5)
    thread = threading.Thread(target=answerer, daemon=True); thread.start()
    result = internal("dynamic-hold-answered", [
        "Good morning, Example Auto, how can I help?",
        "I'm doing good. What can I do for you?",
        "Can he leave it overnight?",
        "We start with a scan and timing data check.",
        "The initial fee is 150 dollars, and half is credited."],
        hold={"audio": "music", "timeout_seconds": 25, "check_in_seconds": 0.7})
    thread.join(timeout=10)
    return result, supplied


def online_mock():
    seen = {}
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen["query"] = parse_qs(urlparse(self.path).query).get("q", [""])[0]
            body = json.dumps({
                "answer": "The mock public source says the threshold changes on January 1, 2027.",
                "source_url": "https://example.invalid/public-threshold",
                "title": "Mock public source"}).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body))); self.end_headers()
            self.wfile.write(body)
        def log_message(self, *args):
            pass
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        result = internal("dynamic-online-lookup", [
            "Good morning, Example Auto, how can I help?",
            "I'm doing good. What can I do for you?",
            "When does the Delaware emissions waiver threshold change?",
            "We start with a scan and timing data check.",
            "The initial fee is 150 dollars, and half is credited."],
            hold={"audio": "tone", "timeout_seconds": 5, "check_in_seconds": 2},
            online_lookup={"endpoint": f"http://127.0.0.1:{server.server_port}/search",
                           "lookup_timeout_seconds": 5})
    finally:
        server.shutdown()
    return result, seen


def main():
    if DATA.exists():
        shutil.rmtree(DATA)
    template = make_profiles()
    units = unit_checks(template)
    outbound, inbound, simulated, recordings = wifi_calls()

    out_ai = ai_turns(outbound)
    assert actions(outbound)[:3] == ["greeting", "context-then-ask", "answer-from-source"], outbound["turns"]
    assert "P0018" not in " ".join(t["spoken"] for t in out_ai[:2])
    assert "98,500" not in " ".join(t["spoken"] for t in out_ai)  # unused detail stayed put
    assert "P0018" in out_ai[2]["spoken"] and out_ai[2]["source"]["source"] == "diagnostic-report.md"
    assert "AI assistant" in out_ai[0]["spoken"] and "recorded" in out_ai[0]["spoken"]
    assert "2017 Nissan Pathfinder" in out_ai[1]["spoken"]

    in_ai = ai_turns(inbound)
    assert actions(inbound)[:4] == ["inbound-greeting", "ask-missing-context",
                                     "ask-missing-context", "answer-from-source"], inbound["turns"]
    assert "150 dollars" not in " ".join(t["spoken"] for t in in_ai[:3])
    assert "150 dollars" in in_ai[3]["spoken"]
    assert len(recordings) == 2 and all(r and r["rtp_packets_recorded"] > 100 for r in recordings)

    busy = internal("dynamic-busy", [
        "Good morning, Example Auto, how can I help?",
        "We're really busy right now.", "Tomorrow after nine."])
    assert "busy" in actions(busy) and busy["conversation_state"]["callback"]

    refused = internal("dynamic-price-refused", [
        "Good morning, Example Auto, how can I help?",
        "I'm doing good. What can I do for you?",
        "We cannot quote prices over the phone.",
        "The starting diagnostic fee is 150 dollars.",
        "Yes, half is credited toward the repair."])
    assert "negotiation" in actions(refused), refused["turns"]
    assert "price-refused" in refused["conversation_state"]["branches"]

    held, supplied = hold_answered()
    assert supplied.get("relayed") and "overnight" in supplied["relayed"]["question"].lower()
    assert supplied["relayed"]["call_context"]["context"]["vehicle"] == "2017 Nissan Pathfinder"
    assert "hold" in actions(held) and "hold-check-in" in actions(held)
    assert any(t.get("action") == "hold-audio" for t in held["turns"])
    assert any("leave it overnight" in t["spoken"] for t in ai_turns(held))

    timed = internal("dynamic-hold-timeout", [
        "Good morning, Example Auto, how can I help?",
        "I'm doing good. What can I do for you?",
        "Can he leave it overnight?",
        "Call me tomorrow after nine."],
        hold={"audio": "silence", "timeout_seconds": 1.2, "check_in_seconds": 0.5})
    assert "hold-timeout" in actions(timed), timed["turns"]
    assert "don't want to guess" in " ".join(t["spoken"] for t in ai_turns(timed))
    assert timed["conversation_state"]["callback"]

    online, seen = online_mock()
    assert "Pathfinder" not in seen["query"] and "Alex" not in seen["query"], seen
    assert online["conversation_state"]["online_sources"][0]["source_url"] == \
        "https://example.invalid/public-threshold"
    assert any("January 1, 2027" in t["spoken"] for t in ai_turns(online))

    def brief(result):
        return {"audio_path": result["audio_path"],
                "transcript_path": result["transcript_path"],
                "duration_seconds": result["duration_seconds"],
                "actions": actions(result),
                "branches": result["conversation_state"]["branches"],
                "ai": [t["spoken"] for t in ai_turns(result)],
                "heard": [t["heard_by_stt"] for t in result["turns"] if t.get("role") == "other"]}
    print(json.dumps({"units": units, "wifi_outbound": brief(outbound),
                      "wifi_inbound": brief(inbound), "simulated_caller": simulated,
                      "server_recordings": recordings, "busy": brief(busy),
                      "price_refused": brief(refused), "hold_answered": brief(held),
                      "relayed_question": supplied["relayed"],
                      "hold_timeout": brief(timed), "online": brief(online),
                      "mock_query": seen}, indent=2))


if __name__ == "__main__":
    main()
