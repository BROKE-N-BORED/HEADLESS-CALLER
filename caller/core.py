"""Original headless caller tool.

Real SIP signalling + RTP/PCMU audio over TCP loopback (UDP is sandbox-blocked), Piper TTS,
faster-whisper STT, editable call profiles, dynamic conversation or guarded local-Ollama phrasing.

The loopback test refuses external destinations. caller.sip_provider adds
standard SIP provider-account WiFi calling; reaching a real telephone number
still requires a lawful provider account/trunk and number, none of which are
included, selected by default, or simulated as if present.
"""
from __future__ import annotations

import audioop
import base64
import hashlib
import json
import mimetypes
import shutil
import os
import re
import socket
import struct
import subprocess
import tempfile
import time
import urllib.request
import uuid
import wave
from pathlib import Path

from . import conversation as conversation_engine
from .conversation import ConversationEngine, index_sources

BASE = Path(__file__).resolve().parent.parent
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
PROFILE_FIELDS = {
    "id", "name", "purpose", "greeting_template", "context_fields",
    "questions", "limits", "callback_handling", "closing", "script",
    "rules", "facts", "script_mode", "script_approved",
    # The profile is the home for everything call-specific; the engine only
    # executes/enforces it and stores history. See README architecture.
    "contact", "scheduling", "call_handling", "handoff",
    "voice_model_language", "results_to_collect", "conversation",
}
# Disclosure is engine behaviour, never a profile setting.
DISCLOSURE = conversation_engine.DISCLOSURE + "."


def data_dir() -> Path:
    return Path(os.environ.get("CALLER_DATA_DIR", BASE))


def _profiles() -> Path:
    p = data_dir() / "profiles"; p.mkdir(parents=True, exist_ok=True); return p


def validate_profile(profile: dict) -> dict:
    errors = []
    if not isinstance(profile, dict):
        return {"valid": False, "errors": ["profile must be an object"]}
    extra = sorted(set(profile) - PROFILE_FIELDS)
    if extra: errors.append(f"unknown fields: {', '.join(extra)}")
    if not SLUG.match(str(profile.get("id", ""))): errors.append("id must be a lowercase slug")
    for f in ("name", "purpose", "greeting_template", "callback_handling", "closing", "script"):
        if not str(profile.get(f, "")).strip(): errors.append(f"{f} is required")
    if "{caller_name}" not in str(profile.get("greeting_template", "")):
        errors.append("greeting_template must include {caller_name}")
    if "{context_summary}" in str(profile.get("greeting_template", "")):
        errors.append("greeting_template must not dump context; context follows the greeting exchange")
    convo = profile.get("conversation", {})
    if not isinstance(convo, dict):
        errors.append("conversation must be an object")
    else:
        purposes = convo.get("purpose_types", {})
        if not isinstance(purposes, dict):
            errors.append("conversation.purpose_types must be an object")
        selected = convo.get("selected_purpose_type")
        if selected is not None and selected not in purposes:
            errors.append("selected_purpose_type must be null or a profile purpose type")
        for path in ("outbound", "inbound", "hold", "online_lookup", "source_use", "identity"):
            if path in convo and not isinstance(convo[path], dict):
                errors.append(f"conversation.{path} must be an object")
    def disclosure_keys(v):
        if isinstance(v, dict):
            return [k for k, x in v.items() if "disclosure" in k.lower()
                    or k.lower() in ("disclose_ai", "disclose_recording", "hide_ai",
                                     "hide_recording", "claim_human") or disclosure_keys(x)]
        return [k for x in v for k in disclosure_keys(x)] if isinstance(v, list) else []
    if disclosure_keys(profile):
        errors.append("AI/recording disclosure is fixed engine behaviour, not a profile field")
    for f in ("context_fields", "questions"):
        v = profile.get(f)
        if not isinstance(v, list) or not v or not all(isinstance(x, str) and x.strip() for x in v):
            errors.append(f"{f} must be a non-empty list of strings")
    limits = profile.get("limits")
    if not isinstance(limits, dict) or not isinstance(limits.get("may_agree"), list) \
            or not isinstance(limits.get("may_not_agree"), list) or not limits.get("may_not_agree"):
        errors.append("limits needs may_agree and a non-empty may_not_agree list")
    rules = profile.get("rules", {})
    if not isinstance(rules, dict) or any(
            not isinstance(rules.get(k, []), list) for k in
            ("must_ask", "may_answer", "never_share", "never_agree")):
        errors.append("rules needs list fields must_ask/may_answer/never_share/never_agree")
    facts = profile.get("facts", [])
    if not isinstance(facts, list) or not all(
            isinstance(f, dict) and str(f.get("text", "")).strip()
            and isinstance(f.get("shareable"), bool) for f in facts):
        errors.append("facts must be [{text, shareable: bool}]")
    if profile.get("script_mode", "user-written") not in ("user-written", "template", "generated"):
        errors.append("script_mode must be user-written, template, or generated")
    text = json.dumps(profile).lower()
    for bad in ("do not disclose", "don't disclose", "do not mention ai",
                "don't mention ai", "hide the recording", "pretend to be human",
                "say you are human", "claim to be human", "secretly record", "spoof"):
        if bad in text: errors.append(f"refused instruction in profile: {bad}")
    def credential_keys(v):
        if isinstance(v, dict):
            return [k for k, x in v.items()
                    if k.lower() in ("password", "passwd", "secret", "api_key", "token", "credentials")
                    or credential_keys(x)]
        return [k for x in v for k in credential_keys(x)] if isinstance(v, list) else []
    if credential_keys(profile):
        errors.append("credentials never belong in a profile; use runtime environment/secure config")
    return {"valid": not errors, "errors": errors}


def _path(pid: str) -> Path:
    if not SLUG.match(pid or ""): raise ValueError("invalid profile id")
    return _profiles() / f"{pid}.json"


def profile_create(profile: dict) -> dict:
    v = validate_profile(profile)
    if not v["valid"]: raise ValueError("; ".join(v["errors"]))
    p = _path(profile["id"])
    if p.exists(): raise ValueError("profile already exists")
    p.write_text(json.dumps(profile, indent=2) + "\n")
    return {"status": "created", "profile": profile}


def profile_list(_: dict | None = None) -> dict:
    return {"profiles": [json.loads(p.read_text()) for p in sorted(_profiles().glob("*.json"))],
            "templates": [json.loads(p.read_text()) for p in sorted((BASE / "templates").glob("*.json"))],
            "selected_by_default": None}


def profile_get(pid: str) -> dict:
    p = _path(pid)
    if not p.exists(): raise ValueError("profile not found")
    return {"profile": json.loads(p.read_text())}


def profile_update(pid: str, changes: dict) -> dict:
    cur = profile_get(pid)["profile"]
    if "id" in changes and changes["id"] != pid: raise ValueError("id cannot be changed")
    cur.update(changes)
    v = validate_profile(cur)
    if not v["valid"]: raise ValueError("; ".join(v["errors"]))
    _path(pid).write_text(json.dumps(cur, indent=2) + "\n")
    return {"status": "updated", "profile": cur}


def profile_delete(pid: str) -> dict:
    p = _path(pid)
    if not p.exists(): raise ValueError("profile not found")
    p.unlink(); shutil.rmtree(_profiles() / f"{pid}.attachments", ignore_errors=True)
    return {"status": "deleted", "id": pid}


def _attach_dir(pid: str) -> Path:
    profile_get(pid)
    p = _profiles() / f"{pid}.attachments"; p.mkdir(parents=True, exist_ok=True); return p


def _index(pid: str) -> list:
    f = _attach_dir(pid) / "index.json"
    return json.loads(f.read_text()) if f.exists() else []


def _save_index(pid: str, items: list):
    (_attach_dir(pid) / "index.json").write_text(json.dumps(items, indent=2) + "\n")


def attachment_add(a: dict) -> dict:
    """Store a local reference. Text/MD/JSON and text PDFs are extracted
    locally (pdftotext). No OCR engine is installed on this VM, so images
    are stored with hash/metadata plus caller-supplied notes/extracted_text.
    Attachments are private unless shareable is explicitly true."""
    pid, name = a["id"], Path(str(a["name"])).name
    if not name or name in (".", ".."): raise ValueError("invalid attachment name")
    items = _index(pid)
    if any(i["name"] == name for i in items): raise ValueError("attachment already exists")
    dest = _attach_dir(pid) / name
    if a.get("source_path"):
        src = Path(a["source_path"]).expanduser()
        if not src.is_file(): raise ValueError("source_path not found")
        shutil.copyfile(src, dest)
    elif a.get("content_base64") is not None:
        dest.write_bytes(base64.b64decode(a["content_base64"]))
    elif a.get("content_text") is not None:
        dest.write_text(str(a["content_text"]))
    else:
        raise ValueError("give source_path, content_text, or content_base64")
    suffix, extracted, method = dest.suffix.lower(), str(a.get("extracted_text", "")), "supplied" if a.get("extracted_text") else None
    if not extracted and suffix in (".txt", ".md", ".json"):
        extracted, method = dest.read_text(errors="replace"), "local-text"
    elif not extracted and suffix == ".pdf" and shutil.which("pdftotext"):
        r = subprocess.run(["pdftotext", str(dest), "-"], capture_output=True, text=True)
        extracted, method = (r.stdout, "pdftotext") if r.returncode == 0 else ("", None)
    meta = {"name": name, "sha256": hashlib.sha256(dest.read_bytes()).hexdigest(),
            "bytes": dest.stat().st_size, "media_type": mimetypes.guess_type(name)[0],
            "shareable": bool(a.get("shareable", False)), "notes": str(a.get("notes", "")),
            "extracted_text": extracted, "extraction": method,
            "ocr": "not available on this VM (no tesseract); supply extracted_text/notes for images"
                   if suffix in (".png", ".jpg", ".jpeg", ".webp", ".gif") else None}
    items.append(meta); _save_index(pid, items)
    return {"status": "attached", "attachment": meta}


def attachment_list(pid: str) -> dict:
    return {"attachments": [{k: v for k, v in i.items() if k != "extracted_text"} for i in _index(pid)]}


def attachment_get(pid: str, name: str) -> dict:
    for i in _index(pid):
        if i["name"] == Path(name).name: return {"attachment": i}
    raise ValueError("attachment not found")


def attachment_remove(pid: str, name: str) -> dict:
    items, name = _index(pid), Path(name).name
    if not any(i["name"] == name for i in items): raise ValueError("attachment not found")
    (_attach_dir(pid) / name).unlink(missing_ok=True)
    _save_index(pid, [i for i in items if i["name"] != name])
    return {"status": "removed", "name": name}


def script_generate(a: dict) -> dict:
    """Editable draft, never auto-approved. Engine must be chosen explicitly:
    'deterministic' ($0, no model) or 'ollama' with an explicit local model.
    Only shareable facts/sources enter the draft."""
    if a.get("engine") not in ("deterministic", "ollama"):
        raise ValueError("engine must be chosen explicitly: deterministic or ollama")
    profile = a.get("profile") or profile_get(a["id"])["profile"]
    rules = profile.get("rules", {})
    shareable = [f["text"] for f in profile.get("facts", []) if f.get("shareable")]
    sources = []
    if a.get("id"):
        sources = [i["extracted_text"] for i in _index(a["id"]) if i.get("shareable") and i.get("extracted_text")]
    needs = str(a.get("needs", "")).strip()
    if a["engine"] == "ollama":
        if not a.get("model"): raise ValueError("model must be chosen explicitly")
        draft = _ollama_turn(a, {"purpose": profile["purpose"], "needs": needs,
            "shareable_facts": shareable, "shareable_sources": sources, "rules": rules,
            "questions": profile["questions"], "limits": profile["limits"]}, [])
    else:
        lines = [f"Purpose: {profile['purpose']}" + (f" Needs: {needs}" if needs else ""),
                 "Wait for their greeting, respond naturally, then give context before any ask. "
                 + DISCLOSURE + " Never lead with a price demand or dump source files.",
                 "Context you may give: " + ("; ".join(shareable) or "only the brief's context summary.")]
        if sources: lines.append("Shareable source material: " + " ".join(s.strip() for s in sources))
        lines += ["Ask, one at a time: " + "; ".join(profile["questions"] + rules.get("must_ask", [])),
                  "You may answer: " + ("; ".join(rules.get("may_answer", [])) or "nothing beyond the brief."),
                  "Never share: " + ("; ".join(rules.get("never_share", [])) or "private attachment contents."),
                  "Never agree to: " + "; ".join(profile["limits"]["may_not_agree"] + rules.get("never_agree", [])),
                  f"Callback: {profile['callback_handling']}", f"Close: {profile['closing']}"]
        draft = "\n".join(lines)
    return {"status": "draft", "approved": False, "engine": a["engine"],
            "model": a.get("model"), "script": draft}


def script_set(a: dict) -> dict:
    mode = a.get("script_mode")
    if mode not in ("user-written", "template", "generated"):
        raise ValueError("script_mode must be chosen explicitly")
    return profile_update(a["id"], {"script": a["script"], "script_mode": mode,
                                    "script_approved": bool(a.get("approved", False))})


def validate_brief(brief: dict, profile: dict, mode: str = "internal-test",
                   direction: str = "outbound") -> dict:
    errors = []
    if direction not in ("outbound", "inbound"):
        errors.append("direction must be outbound or inbound")
    if mode == "sip-provider":
        check = destination_check(brief.get("destination", ""), mode=mode)
        if not check["allowed"]: errors.append(check["reason"])
    elif brief.get("destination") != "internal-test":
        errors.append("destination must be 'internal-test' unless sip-provider mode is chosen explicitly")
    if not str(brief.get("caller_name", "")).strip():
        errors.append("caller_name is required")
    if direction == "outbound":
        if not str(brief.get("context_summary", "")).strip():
            errors.append("context_summary is required")
        ctx = brief.get("context") or {}
        for f in profile.get("context_fields", []):
            if not str(ctx.get(f, "")).strip(): errors.append(f"context.{f} is required")
    if brief.get("assistant_name") and brief.get("assistant_name") in (
            brief.get("caller_name"), brief.get("represented_name")):
        errors.append("assistant_name must not impersonate the person represented")
    return {"valid": not errors, "errors": errors}


def _render(value, values):
    if isinstance(value, str):
        for key, replacement in values.items():
            value = value.replace("{" + key + "}", str(replacement))
        return value
    if isinstance(value, list):
        return [_render(v, values) for v in value]
    if isinstance(value, dict):
        return {k: _render(v, values) for k, v in value.items()}
    return value


def prepare_call(args: dict) -> dict:
    profile = args.get("profile") or profile_get(args["profile_id"])["profile"]
    brief = args["brief"]
    mode = args.get("call_mode", "internal-test")
    direction = args.get("direction") or brief.get("direction") or "outbound"
    convo = profile.get("conversation") or {}
    purpose_type = (args.get("purpose_type") or brief.get("purpose_type")
                    or convo.get("selected_purpose_type"))
    pv, bv = validate_profile(profile), validate_brief(brief, profile, mode, direction)
    if purpose_type is not None and purpose_type not in (convo.get("purpose_types") or {}):
        bv["errors"].append("purpose_type must be null or one of the profile purpose types")
        bv["valid"] = False
    if not pv["valid"] or not bv["valid"]:
        return {"valid": False, "profile_errors": pv["errors"], "brief_errors": bv["errors"]}
    identity = convo.get("identity") or {}
    values = {"caller_name": brief["caller_name"],
              "represented_name": brief.get("represented_name") or brief["caller_name"],
              "assistant_name": brief.get("assistant_name") or identity.get("assistant_name") or "",
              "business_name": brief.get("business_name") or identity.get("business_name") or profile["name"],
              "context_summary": brief.get("context_summary", ""),
              **(brief.get("context") or {})}
    try:
        questions = [q.format(**values) for q in
                     profile["questions"] + profile.get("rules", {}).get("must_ask", [])]
        closing = profile["closing"].format(**values)
    except KeyError as e:
        if direction == "outbound":
            return {"valid": False, "profile_errors": [], "brief_errors": [f"missing template value {e}"]}
        questions, closing = [], profile["closing"]
    facts = [f["text"] for f in profile.get("facts", []) if f.get("shareable")]
    attachments = ([{"name": i["name"], "text": i["extracted_text"]}
                    for i in _index(profile["id"])
                    if i.get("shareable") and i.get("extracted_text")]
                   if args.get("profile_id") else [])
    # Source files become indexed call memory. Private files/facts never
    # enter the prepared call at all.
    source_index = index_sources(
        attachments + ([{"name": "shareable profile facts", "text": chr(10).join(facts)}]
                       if facts else []))
    prepared = {"valid": True, "profile_id": profile["id"], "profile_name": profile["name"],
            "direction": direction, "purpose_type": purpose_type,
            "caller_name": brief["caller_name"],
            "represented_name": values["represented_name"],
            "assistant_name": values["assistant_name"] or None,
            "business_name": values["business_name"],
            "time_of_day": brief.get("time_of_day"),
            "context_summary": brief.get("context_summary", ""),
            "context": brief.get("context") or {},
            "conversation": _render(convo, values),
            "questions": questions, "limits": profile["limits"],
            "callback_handling": profile["callback_handling"], "closing": closing,
            "script": profile["script"], "script_mode": profile.get("script_mode"),
            "script_approved": bool(profile.get("script_approved", False)),
            "rules": profile.get("rules", {}), "shareable_facts": facts,
            "shareable_sources": [i["text"] for i in attachments],
            "source_files": [i["name"] for i in attachments],
            "source_index": source_index,
            "profile_execution": {k: profile.get(k) for k in
                ("contact", "scheduling", "call_handling", "handoff",
                 "voice_model_language", "results_to_collect")},
            "destination": brief["destination"], "call_mode": mode}
    # A preview only: the real first outbound turn waits for and mirrors
    # the other party's greeting.
    engine = ConversationEngine(prepared)
    prepared["introduction"] = (engine.start() or
                                engine._outbound_greeting(""))["text"]
    return prepared


def _spoken_text(text: str) -> str:
    """Make written details sound like a person on a phone, not a file."""
    text = str(text).replace("—", ", ").replace("–", "-")
    digits = {"0": "zero", "1": "one", "2": "two", "3": "three", "4": "four",
              "5": "five", "6": "six", "7": "seven", "8": "eight", "9": "nine"}
    text = re.sub(r"\b([A-Z])(\d{4})\b",
                  lambda m: m.group(1) + " " + " ".join(digits[d] for d in m.group(2)), text)
    text = re.sub(r"\$\s*(\d+(?:\.\d+)?)", r"\1 dollars", text)
    return re.sub(r"\s+", " ", text).strip()


def _tts_pcm8k(text: str, voice: str, tmp: Path) -> bytes:
    piper = BASE / ".venv" / "bin" / "piper"
    wav, raw = tmp / "u.wav", tmp / "u.raw"
    # The only voice installed here is Piper en_US-lessac-medium.  Slightly
    # slower pacing, softer prosody variation and real sentence pauses are
    # less script-read than Piper's defaults; turns themselves stay short.
    subprocess.run([str(piper), "-m", voice, "-f", str(wav),
                    "--length-scale", "1.06", "--noise-scale", "0.56",
                    "--noise-w-scale", "0.72", "--sentence-silence", "0.18"],
                   input=_spoken_text(text).encode(), check=True, capture_output=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav),
                    "-ar", "8000", "-ac", "1", "-f", "s16le", str(raw)], check=True)
    return raw.read_bytes()


def _transcribe_pcm(stt, pcm: bytes) -> str:
    if not pcm:
        return ""
    import numpy as np
    samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
    if len(samples) < 2:
        return ""
    samples = np.interp(np.linspace(0, len(samples) - 1, len(samples) * 2),
                        np.arange(len(samples)), samples).astype(np.float32)
    segments, _ = stt.transcribe(samples, language="en", vad_filter=True)
    return " ".join(s.text.strip() for s in segments).strip()


def _ollama_phraser(args: dict, prepared: dict):
    """Local-model phrasing inside deterministic guardrails.

    The state engine decides the action and facts.  The model may only make
    that one short turn sound natural; unsafe/unavailable output falls back
    to the deterministic turn in ConversationEngine.
    """
    def phrase(turn, state, heard):
        body = json.dumps({"model": args["model"], "stream": False,
            "prompt": (
                "Rewrite one phone turn naturally and briefly, with contractions. "
                "Keep every fact, question, AI/recording disclosure and limit. "
                "Do not add facts, do not claim to be human, do not dump context. "
                "Return only the spoken turn.\n"
                f"Direction: {prepared.get('direction')}; purpose: {prepared.get('purpose_type')}\n"
                f"They just said: {heard}\nState: {json.dumps(state)}\n"
                f"Turn: {turn['text']}")}).encode()
        req = urllib.request.Request(
            args.get("ollama_host", "http://127.0.0.1:11434") + "/api/generate",
            data=body, headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=float(args.get("model_timeout_seconds", 20))) as r:
            return json.loads(r.read())["response"].strip().strip('"')
    return phrase


def _make_conversation(args: dict, prepared: dict) -> ConversationEngine:
    engine = args.get("engine")
    if engine not in ("dynamic", "scripted", "ollama"):
        raise ValueError("engine must be dynamic or ollama")
    if engine == "ollama" and not args.get("model"):
        raise ValueError("model must be chosen explicitly")
    return ConversationEngine(
        prepared, phraser=_ollama_phraser(args, prepared) if engine == "ollama" else None)


def _merged_config(profile_config: dict | None, runtime: dict | None) -> dict:
    out = {k: v for k, v in (profile_config or {}).items() if v is not None}
    out.update({k: v for k, v in (runtime or {}).items() if v is not None})
    return out


def _deliver_turn(turn, engine, prepared, args, speak, send_pcm=None):
    """Speak a turn and, for a hold, keep the call held until resolution."""
    if turn is None:
        return None
    speak(turn["text"], turn)
    while turn.get("action") == "hold":
        convo = prepared.get("conversation") or {}
        hold_cfg = _merged_config(convo.get("hold"), args.get("hold"))
        timeout = float(hold_cfg.get("timeout_seconds") or 0)
        check_in = float(hold_cfg.get("check_in_seconds") or 0)
        audio_kind = hold_cfg.get("audio") or "silence"
        hold = turn["hold"]
        started = time.monotonic()
        answer = online = None
        relay = None

        def hold_for(seconds):
            if send_pcm and seconds > 0:
                send_pcm(conversation_engine.hold_audio_pcm(audio_kind, seconds),
                         {"action": "hold-audio", "text": "", "hold_audio": audio_kind})
            if seconds > 0:
                time.sleep(seconds)  # the caller really is on hold for this long

        if hold.get("kind") == "online":
            hold_for(min(0.5, timeout) if timeout else 0.5)
            lookup_cfg = _merged_config(convo.get("online_lookup"), args.get("online_lookup"))
            try:
                online = conversation_engine.online_lookup(
                    hold["question"], prepared, lookup_cfg)
            except Exception:
                online = None  # fall through to relay/callback, never guess
        if not online and timeout > 0:
            relay = conversation_engine.hold_question_create(hold["question"], {
                "profile_id": prepared.get("profile_id"),
                "direction": prepared.get("direction"),
                "purpose_type": prepared.get("purpose_type"),
                "context_summary": prepared.get("context_summary"),
                "context": prepared.get("context"),
                "conversation": engine.history,
                "state": engine.snapshot()})
            last_check = time.monotonic()
            while time.monotonic() - started < timeout:
                item = conversation_engine.hold_question_get(relay["id"])
                if item and item.get("status") == "answered":
                    answer = item["answer"]
                    break
                hold_for(0.1)
                if check_in and time.monotonic() - last_check >= check_in \
                        and time.monotonic() - started < timeout:
                    speak("Thanks for holding, I'm still checking on that.",
                          {"action": "hold-check-in", "text": "Thanks for holding, I'm still checking on that."})
                    last_check = time.monotonic()
            if not answer:
                conversation_engine.hold_question_expire(relay["id"])
        turn = engine.resume_hold(answer, online=online)
        if relay:
            turn["relay_question_id"] = relay["id"]
        if online:
            turn["online_source"] = online
        speak(turn["text"], turn)
    return turn


class SipRtpLoopback:
    """Real SIP over TCP + RTP/PCMU over TCP (RFC 4571 length framing)
    on 127.0.0.1. This VM sandbox blocks UDP sendto (EPERM, probed
    2026-12-15), so IP/UDP transport is not claimed as tested here."""
    def __init__(self):
        self.log=[]; self.seq={"caller":1000,"callee":5000}; self.ts={"caller":0,"callee":0}
        self.sip=self._pair(); self.rtp=self._pair()
    @staticmethod
    def _pair():
        srv=socket.socket(); srv.bind(("127.0.0.1",0)); srv.listen(1)
        client=socket.socket(); client.connect(srv.getsockname())
        server,_=srv.accept(); srv.close()
        for s in (client,server): s.settimeout(3)
        return {"caller":client,"callee":server}
    @staticmethod
    def _send(sock,data): sock.sendall(struct.pack("!H",len(data))+data)
    @staticmethod
    def _recv(sock):
        head=b""
        while len(head)<2:
            chunk=sock.recv(2-len(head))
            if not chunk: raise RuntimeError("connection closed")
            head+=chunk
        n=struct.unpack("!H",head)[0]; data=b""
        while len(data)<n: data+=sock.recv(n-len(data))
        return data
    def _sip(self,src,msg):
        dst="callee" if src=="caller" else "caller"
        # SIP/TCP messages are Content-Length framed; our reader uses the
        # same length prefix as the media channel for a simple local stack.
        self._send(self.sip[src],msg.encode())
        got=self._recv(self.sip[dst]).decode(); self.log.append(got.splitlines()[0]); return got
    def connect(self):
        r=self.rtp["caller"].getsockname()[1]; d=self.sip["callee"].getsockname()[1]
        sdp=(f"v=0\r\no=- 1 1 IN IP4 127.0.0.1\r\ns=internal-test\r\nc=IN IP4 127.0.0.1\r\n"
             f"t=0 0\r\nm=audio {r} RTP/AVP 0\r\na=rtpmap:0 PCMU/8000\r\n")
        invite=(f"INVITE sip:internal-test@127.0.0.1:{d} SIP/2.0\r\nVia: SIP/2.0/TCP 127.0.0.1\r\n"
                f"From: <sip:caller@127.0.0.1>;tag=1\r\nTo: <sip:internal-test@127.0.0.1>\r\n"
                f"Call-ID: {uuid.uuid4()}@127.0.0.1\r\nCSeq: 1 INVITE\r\n"
                f"Content-Type: application/sdp\r\nContent-Length: {len(sdp)}\r\n\r\n{sdp}")
        got=self._sip("caller",invite); assert got.startswith("INVITE ") and "PCMU/8000" in got
        ok=f"SIP/2.0 200 OK\r\nCSeq: 1 INVITE\r\nContent-Type: application/sdp\r\nContent-Length: {len(sdp)}\r\n\r\n{sdp}"
        assert self._sip("callee",ok).startswith("SIP/2.0 200")
        self._sip("caller",f"ACK sip:internal-test@127.0.0.1:{d} SIP/2.0\r\nCSeq: 1 ACK\r\nContent-Length: 0\r\n\r\n")
    def send_audio(self,who,pcm):
        dst="callee" if who=="caller" else "caller"
        mulaw=audioop.lin2ulaw(pcm,2)
        packets=[mulaw[i:i+160] for i in range(0,len(mulaw),160)]
        for i,payload in enumerate(packets):
            header=struct.pack("!BBHII",0x80,0x80 if i==0 else 0,self.seq[who]&0xFFFF,
                               self.ts[who],0xCA11 if who=="caller" else 0xCA12)
            self._send(self.rtp[who],header+payload)
            self.seq[who]+=1; self.ts[who]+=len(payload)
        received=[]
        for _ in packets:
            data=self._recv(self.rtp[dst])
            assert data[0]==0x80 and (data[1]&0x7F)==0
            received.append(data[12:])
        return audioop.ulaw2lin(b"".join(received),2),len(received)
    def close(self):
        d=self.sip["callee"].getsockname()[1]
        self._sip("caller",f"BYE sip:internal-test@127.0.0.1:{d} SIP/2.0\r\nCSeq: 2 BYE\r\nContent-Length: 0\r\n\r\n")
        self._sip("callee","SIP/2.0 200 OK\r\nCSeq: 2 BYE\r\nContent-Length: 0\r\n\r\n")
        for pair in (self.sip,self.rtp):
            for s in pair.values(): s.close()


def _ollama_turn(args: dict, prepared: dict, history: list) -> str:
    """Script-draft helper; live turns use _ollama_phraser guardrails."""
    body = json.dumps({"model": args["model"], "stream": False,
        "prompt": ("You are a disclosed AI phone assistant. Draft editable profile "
                   "guidance for a dynamic conversation, not a monologue. Wait for "
                   "the other party, give context before any ask, and pull source "
                   "details only when appropriate.\n"
                   f"Prepared: {json.dumps(prepared)}\nHistory: {json.dumps(history)}")}).encode()
    req = urllib.request.Request(args.get("ollama_host", "http://127.0.0.1:11434") + "/api/generate",
                                 data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.loads(r.read())["response"].strip()


def run_internal_test(args: dict) -> dict:
    """Dynamic local call. Explicit engine, voice, STT and simulated replies.

    Simulated speech really goes through RTP and STT; the engine sees the
    heard text, not the fixture, and chooses its next turn from that.
    """
    for f in ("engine", "voice", "stt_model", "simulated_replies"):
        if not args.get(f):
            raise ValueError(f"{f} must be chosen explicitly; nothing is selected by default")
    prepared = prepare_call(args)
    if not prepared["valid"]:
        return {"status": "invalid", **prepared}
    engine = _make_conversation(args, prepared)
    replies = list(args["simulated_replies"])
    if not replies:
        raise ValueError("need at least one simulated reply")
    from faster_whisper import WhisperModel
    stt = WhisperModel(args["stt_model"], device="cpu", compute_type="int8",
                       download_root=str(BASE / "models" / "whisper"))
    out = data_dir() / "output"; out.mkdir(parents=True, exist_ok=True)
    stamp = args.get("test_id") or time.strftime("%Y%m%d-%H%M%S")
    if not SLUG.match(stamp):
        raise ValueError("test_id must be a slug")
    call = SipRtpLoopback(); turns = []; combined = b""; total_packets = 0
    ai_who = "caller" if prepared["direction"] == "outbound" else "callee"
    other_who = "callee" if ai_who == "caller" else "caller"
    try:
        call.connect()
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)

            def record(who, role, text, pcm, packets, turn=None):
                nonlocal combined, total_packets
                total_packets += packets
                combined += pcm + (b"\x00" * 4800 if text else b"")  # natural gap
                heard = _transcribe_pcm(stt, pcm) if text else ""
                item = {"speaker": who, "role": role, "spoken": text,
                        "heard_by_stt": heard, "rtp_packets": packets}
                if turn:
                    item.update({k: turn[k] for k in
                                 ("action", "done", "source", "state", "hold",
                                  "relay_question_id", "online_source", "hold_audio",
                                  "phrased_by", "dtmf") if k in turn})
                turns.append(item)
                return heard

            def speak_ai(text, turn=None):
                pcm, packets = call.send_audio(ai_who, _tts_pcm8k(text, args["voice"], tmp))
                return record(ai_who, "ai", text, pcm, packets, turn)

            def send_hold(pcm, turn=None):
                received, packets = call.send_audio(ai_who, pcm)
                return record(ai_who, "ai", "", received, packets, turn)

            first = engine.start()  # outbound: None, we wait for their greeting
            if first:
                _deliver_turn(first, engine, prepared, args, speak_ai, send_hold)
            for reply in replies:
                if engine.done:
                    break
                pcm, packets = call.send_audio(
                    other_who, _tts_pcm8k(reply, args.get("other_voice") or args["voice"], tmp))
                heard = record(other_who, "other", reply, pcm, packets)
                turn = engine.respond(heard)
                _deliver_turn(turn, engine, prepared, args, speak_ai, send_hold)
    finally:
        try: call.close()
        except Exception: pass
    audio = out / f"{stamp}.wav"
    with wave.open(str(audio), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000); w.writeframes(combined)
    transcript = out / f"{stamp}.transcript.json"
    result = {"status": "completed", "destination": "internal-test",
              "profile_id": prepared["profile_id"], "direction": prepared["direction"],
              "purpose_type": prepared["purpose_type"], "engine": args["engine"],
              "model": args.get("model"), "voice": args["voice"],
              "voice_style": "Piper length 1.06, noise 0.56, width 0.72, sentence silence 0.18s",
              "stt_model": args["stt_model"], "sip_messages": call.log,
              "rtp_packets": total_packets, "audio_path": str(audio),
              "transcript_path": str(transcript),
              "duration_seconds": round(len(combined) / 16000, 2), "turns": turns,
              "conversation_state": engine.snapshot(), "limits": prepared["limits"],
              "answers_collected": [t["heard_by_stt"] for t in turns if t["role"] == "other"],
              "summary": f"Dynamic {prepared['direction']} simulated call using "
                         f"{prepared['profile_id']}; {len(turns)} recorded turns.",
              "action_items": [], "follow_up": "Review transcript; no external call was placed.",
              "boundary": "Loopback only. Real numbers need a carrier/SIP trunk and a number."}
    transcript.write_text(json.dumps(result, indent=2) + "\n")
    return result


def destination_check(destination: str, mode: str | None = None) -> dict:
    d = str(destination or "").strip()
    user = re.sub(r"(?i)^sips?:", "", d).split("@")[0].split(";")[0]
    digits = re.sub(r"\D", "", user)
    if digits in ("911", "112", "999", "988") or (digits.endswith("911") and len(digits) <= 4):
        return {"allowed": False, "reason": "emergency numbers are always blocked"}
    if d == "internal-test":
        return {"allowed": True, "reason": "loopback simulator"}
    if mode != "sip-provider":
        return {"allowed": False, "reason": "external destinations need explicit sip-provider mode and a lawful provider account/number"}
    if not d:
        return {"allowed": False, "reason": "destination is required"}
    return {"allowed": True, "reason": "explicit SIP provider mode; account, authorisation and provider rules still apply"}


def history_delete(a: dict) -> dict:
    stamp = a["test_id"]
    if not SLUG.match(stamp): raise ValueError("invalid test_id")
    removed = []
    for p in (data_dir() / "output" / f"{stamp}.wav", data_dir() / "output" / f"{stamp}.transcript.json"):
        if p.exists(): p.unlink(); removed.append(str(p))
    return {"status": "deleted", "removed": removed}


OPS = {
    "profile_create": lambda a: profile_create(a["profile"]),
    "profile_list": profile_list,
    "profile_get": lambda a: profile_get(a["id"]),
    "profile_update": lambda a: profile_update(a["id"], a["changes"]),
    "profile_delete": lambda a: profile_delete(a["id"]),
    "profile_validate": lambda a: validate_profile(a["profile"]),
    "attachment_add": attachment_add,
    "attachment_list": lambda a: attachment_list(a["id"]),
    "attachment_get": lambda a: attachment_get(a["id"], a["name"]),
    "attachment_remove": lambda a: attachment_remove(a["id"], a["name"]),
    "script_generate": script_generate,
    "script_set": script_set,
    "history_list": lambda a=None: {"calls": [
        {k: json.loads(p.read_text()).get(k) for k in
         ("status", "profile_id", "engine", "audio_path", "transcript_path", "duration_seconds")}
        for p in sorted((data_dir() / "output").glob("*.transcript.json"))]},
    "destination_check": lambda a: destination_check(a.get("destination", ""), a.get("mode")),
    "history_delete": history_delete,
    "hold_question_list": lambda a=None: conversation_engine.hold_question_list(a or {}),
    "hold_question_answer": lambda a: conversation_engine.hold_question_answer(a),
    "prepare_call": prepare_call,
    "run_internal_test": run_internal_test,
    "sip_provider_status": lambda a=None: __import__("caller.sip_provider", fromlist=["x"]).provider_status(a),
    "sip_provider_register": lambda a: __import__("caller.sip_provider", fromlist=["x"]).provider_register(a),
    "sip_provider_call": lambda a: __import__("caller.sip_provider", fromlist=["x"]).provider_call(a),
    "wifi_extension_create": lambda a: __import__("caller.wifi_server", fromlist=["x"]).extension_create(a),
    "wifi_extension_list": lambda a=None: __import__("caller.wifi_server", fromlist=["x"]).extension_list(a),
    "wifi_server_status": lambda a=None: __import__("caller.wifi_server", fromlist=["x"]).server_status(a),
    "wifi_server_serve": lambda a: __import__("caller.wifi_server", fromlist=["x"]).serve(a),
    "phone_status": lambda a=None: __import__("caller.phone_home", fromlist=["x"]).phone_status(a),
    "phone_pair_code": lambda a=None: __import__("caller.phone_home", fromlist=["x"]).phone_pair_code(a),
    "phone_call": lambda a: __import__("caller.phone_home", fromlist=["x"]).phone_call(a),
    "phone_home_serve": lambda a=None: __import__("caller.phone_home", fromlist=["x"]).serve(a),
    "line_status": lambda a=None: __import__("caller.phone_home", fromlist=["x"]).line_status(a),
    "phone_control_status": lambda a=None: __import__("caller.phone_control", fromlist=["x"]).phone_control_status(a),
    "phone_control_devices": lambda a=None: __import__("caller.phone_control", fromlist=["x"]).phone_control_devices(a),
    "phone_control_screen": lambda a=None: __import__("caller.phone_control", fromlist=["x"]).phone_control_screen(a),
    "phone_control_tap": lambda a: __import__("caller.phone_control", fromlist=["x"]).phone_control_tap(a),
    "phone_control_type": lambda a: __import__("caller.phone_control", fromlist=["x"]).phone_control_type(a),
    "phone_control_scroll": lambda a: __import__("caller.phone_control", fromlist=["x"]).phone_control_scroll(a),
    "phone_control_open_app": lambda a: __import__("caller.phone_control", fromlist=["x"]).phone_control_open_app(a),
    "phone_control_call_setup": lambda a: __import__("caller.phone_control", fromlist=["x"]).phone_control_call_setup(a),
    "phone_control_app_call": lambda a: __import__("caller.phone_control", fromlist=["x"]).phone_control_app_call(a),
    "status": lambda a=None: {"status": "ready",
        "external_calling": __import__("caller.sip_provider", fromlist=["x"]).config_present(),
        "sip_provider_mode": "implemented; runtime account required",
        "selected_by_default": {"model": None, "voice": None, "profile": None, "provider": None},
        "boundary": "WiFi/IP transport is ours; real numbers need a lawful provider account/number."},
}
