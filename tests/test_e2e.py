import asyncio, base64, json, subprocess, sys
from pathlib import Path
BASE = Path(__file__).resolve().parent.parent
PY = str(BASE / ".venv" / "bin" / "python")

def cli(op, args):
    r = subprocess.run([PY, str(BASE/"caller_cli.py"), op], input=json.dumps(args).encode(),
                       capture_output=True, cwd=BASE)
    out = json.loads(r.stdout or b"{}")
    assert r.returncode == 0, (op, out, r.stderr.decode())
    return out

async def mcp_test(profile_args):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    params = StdioServerParameters(command=PY, args=[str(BASE/"caller_mcp.py")], cwd=str(BASE))
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as s:
            await s.initialize()
            tools = [t.name for t in (await s.list_tools()).tools]
            assert "run_internal_test" in tools and "attachment_add" in tools, tools
            def parse(r):
                if getattr(r, "structuredContent", None): return r.structuredContent
                return json.loads(r.content[0].text)
            st = parse(await s.call_tool("status", {}))
            assert st["external_calling"] is False
            hist = parse(await s.call_tool("history_list", {}))
            assert hist["calls"], hist
            prep = parse(await s.call_tool("prepare_call", {"args": profile_args}))
            assert prep["valid"], prep
            return {"tools": tools, "status": st, "history_count": len(hist["calls"])}

def main():
    template = json.loads((BASE/"templates/auto-shop.json").read_text())
    profile = dict(template, id="test-auto-shop", name="Synthetic auto shop test",
                   facts=[{"text":"Synthetic sedan, timing codes on one bank.","shareable":True},
                          {"text":"PRIVATE-TEST-SECRET-FACT","shareable":False}])
    try: cli("profile_delete", {"id":"test-auto-shop"})
    except Exception: pass
    print("create", cli("profile_create", {"profile": profile})["status"])
    a = cli("attachment_add", {"id":"test-auto-shop","name":"diagnostic.md","shareable":True,
        "content_text":"Synthetic diagnostic report: codes P0018 and P0300, no real vehicle or person."})
    assert a["attachment"]["sha256"] and "P0018" in a["attachment"]["extracted_text"]
    cli("attachment_add", {"id":"test-auto-shop","name":"private.txt","shareable":False,
        "content_text":"PRIVATE-ATTACHMENT-CONTENT"})
    png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8Xw8AAwMCAO+ip1sAAAAASUVORK5CYII=")
    img = cli("attachment_add", {"id":"test-auto-shop","name":"photo.png","shareable":False,
        "content_base64": base64.b64encode(png).decode(), "notes":"synthetic 1x1 image"})
    assert "not available" in img["attachment"]["ocr"]
    draft = cli("script_generate", {"id":"test-auto-shop","engine":"deterministic","needs":"diagnostic fee and process"})
    assert draft["approved"] is False and "PRIVATE" not in draft["script"]
    edited = draft["script"] + "\nEdited by test: ask politely and take exact notes."
    cli("script_set", {"id":"test-auto-shop","script":edited,"script_mode":"generated","approved":False})
    cli("profile_update", {"id":"test-auto-shop","changes":{"purpose":"Synthetic diagnostic inquiry"}})
    args = {"profile_id":"test-auto-shop","brief":{"destination":"internal-test",
        "caller_name":"Alex Example","context_summary":"It is about a synthetic sedan with timing and misfire codes.",
        "context":{"vehicle":"synthetic sedan","problem":"timing and misfire codes"}}}
    prep = cli("prepare_call", args)
    assert prep["valid"] and "PRIVATE" not in json.dumps(prep), prep
    assert cli("destination_check", {"destination":"911"})["allowed"] is False
    result = cli("run_internal_test", dict(args, engine="scripted", test_id="synthetic-auto-shop",
        voice=str(BASE/"models/en_US-lessac-medium.onnx"), stt_model="tiny.en",
        simulated_replies=["Good morning, Test Auto Shop, how can I help?",
            "I'm doing good. What can I do for you?",
            "We start with a scan and timing data check.",
            "The initial fee is one hundred fifty dollars, and half is credited toward the repair."]))
    assert result["status"] == "completed" and Path(result["audio_path"]).stat().st_size > 10000
    assert result["rtp_packets"] > 100 and any(t["heard_by_stt"] for t in result["turns"])
    # CRUD delete proof on a throwaway profile
    tmp = dict(profile, id="throwaway")
    cli("profile_create", {"profile": tmp}); assert cli("profile_delete", {"id":"throwaway"})["status"] == "deleted"
    m = asyncio.run(mcp_test(args))
    print(json.dumps({"cli_result": {k: result[k] for k in
        ("status","sip_messages","rtp_packets","audio_path","transcript_path","duration_seconds","answers_collected")},
        "turns": result["turns"], "mcp": m}, indent=2))

if __name__ == "__main__":
    main()
