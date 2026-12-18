"""A WiFi endpoint (softphone side) for our own SIP server.

Registers an extension, answers one call, and exchanges real RTP/PCMU
audio. Scripted replies are for tests and assistive use; a human endpoint
can be any standard SIP softphone pointed at the same server. The password
comes from the runtime environment only.
"""
from __future__ import annotations

import json, os, re, secrets, socket, tempfile, threading, time, wave
from pathlib import Path
from queue import Queue

from . import core
from .sip_provider import SipConfig, SipClient, RtpMedia
from .wifi_server import _read_sip


class WifiEndpoint:
    def __init__(self, host, port, domain, extension, timeout=20.0, password=None):
        # Runtime only, either way: the environment, or a caller that read
        # its own private 0600 config (caller.phone_home's program line).
        password = password or os.environ.get("CALLER_WIFI_ENDPOINT_PASSWORD")
        if not password:
            raise ValueError("set CALLER_WIFI_ENDPOINT_PASSWORD at runtime")
        self.cfg = SipConfig(host=host, port=int(port), transport="tcp", domain=domain,
                             username=str(extension), password=password,
                             media_transport="rtp-tcp")
        self.client = SipClient(self.cfg, timeout=timeout)
        self.requests, self.log = Queue(), []

    def register(self, expires=3600):
        result = self.client.register(expires)
        threading.Thread(target=self._reader, daemon=True).start()
        return result

    def _reader(self):
        buffer = self.client.buffer
        try:
            while True:
                msg, buffer = _read_sip(self.client.sock, buffer)
                if msg is None: break
                self.log.append(msg.start)
                if not msg.status: self.requests.put(msg)
        except OSError:
            pass

    def _respond(self, msg, code, reason, body="", extra=()):
        to = msg.header("to")
        if ";tag=" not in to: to += f";tag={secrets.token_hex(4)}"
        lines = [f"SIP/2.0 {code} {reason}"]
        lines += [f"Via: {v}" for v in msg.headers.get("via", [])]
        lines += [f"From: {msg.header('from')}", f"To: {to}",
                  f"Call-ID: {msg.header('call-id')}", f"CSeq: {msg.header('cseq')}",
                  *extra]
        if body: lines.append("Content-Type: application/sdp")
        lines.append(f"Content-Length: {len(body.encode())}")
        self.client.sock.sendall(("\r\n".join(lines) + "\r\n\r\n" + body).encode())

    def _accept_call(self):
        invite = None
        while invite is None:
            msg = self.requests.get(timeout=30)
            if msg.start.startswith("INVITE "): invite = msg
        media = RtpMedia(self.cfg, self.client.local_ip)
        self._respond(invite, 200, "OK", body=media.sdp(self.client.local_ip),
                      extra=[f"Contact: <sip:{self.cfg.username}@{self.client.local_ip}:"
                             f"{self.client.local_port};transport=tcp>"])
        media.listener.settimeout(15)
        media.sock, _ = media.listener.accept(); media.listener.close(); media.listener = None
        return invite, media

    def _answer_bye(self):
        try:
            while True:
                msg = self.requests.get(timeout=5)
                if msg.start.startswith("BYE "):
                    self._respond(msg, 200, "OK"); break
        except Exception:
            pass

    def answer_scripted(self, replies, voice, listen_timeout=8.0,
                        silence=1.0, maximum=30.0):
        """Answer one call: greeting, then one reply per caller turn."""
        with tempfile.TemporaryDirectory() as td:
            # A simulated person should not make the caller wait for TTS.
            rendered = [core._tts_pcm8k(text, voice, Path(td)) for text in replies]
        invite, media = self._accept_call()
        sent = received = 0; heard_packets = []
        if True:
            for i, pcm in enumerate(rendered):
                if i:
                    _pcm, n = media.listen(listen_timeout, silence, maximum)
                    received += n; heard_packets.append(n)
                sent += media.send_pcm(pcm, pace=False)
            _pcm, n = media.listen(listen_timeout, silence, maximum)
            received += n; heard_packets.append(n)
        result = {"extension": self.cfg.username, "invite": invite.start,
                  "rtp_sent": sent, "rtp_received": received,
                  "dtmf_events": list(media.dtmf_events),
                  "caller_turn_packets": heard_packets, "sip_messages": self.log}
        self._answer_bye()
        media.close()
        return result

    def answer_conversation(self, args, listen_timeout=8.0, silence=0.8,
                            maximum=30.0):
        """Answer as the called party with the dynamic profile engine."""
        prepared = core.prepare_call({**args, "direction": "inbound"})
        if not prepared["valid"]:
            return {"status": "invalid", **prepared}
        conversation = core._make_conversation(args, prepared)
        from faster_whisper import WhisperModel
        stt = WhisperModel(args["stt_model"], device="cpu", compute_type="int8",
                           download_root=str(core.BASE / "models" / "whisper"))
        invite, media = self._accept_call()
        turns, combined, sent, received = [], b"", 0, 0
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            def record(role, text, n, heard=None, turn=None):
                item = {"speaker": "callee" if role == "ai" else "caller",
                        "role": role, "spoken": text, "heard_by_stt": heard,
                        "rtp_packets": n}
                if turn:
                    item.update({k: turn[k] for k in
                                 ("action", "done", "source", "state", "hold",
                                  "relay_question_id", "online_source", "hold_audio",
                                  "phrased_by") if k in turn})
                turns.append(item)
            def speak(text, turn=None):
                nonlocal combined, sent
                pcm = core._tts_pcm8k(text, args["voice"], tmp)
                n = media.send_pcm(pcm, pace=False); sent += n
                combined += pcm + b"\x00" * 4800; record("ai", text, n, turn=turn)
            def send_hold(pcm, turn=None):
                nonlocal combined, sent
                n = media.send_pcm(pcm, pace=False); sent += n
                combined += pcm; record("ai", "", n, turn=turn)
            core._deliver_turn(conversation.start(), conversation, prepared,
                               args, speak, send_hold)
            for _ in range(int(args.get("max_conversation_turns") or 24)):
                pcm, n = media.listen(listen_timeout, silence, maximum)
                received += n; combined += pcm + (b"\x00" * 4800 if pcm else b"")
                heard = core._transcribe_pcm(stt, pcm)
                record("other", None, n, heard=heard)
                delivered = core._deliver_turn(
                    conversation.respond(heard), conversation, prepared,
                    args, speak, send_hold)
                if conversation.done or (delivered and delivered.get("done")):
                    break
        self._answer_bye(); media.close()
        result = {"status": "completed", "extension": self.cfg.username,
                  "invite": invite.start, "direction": "inbound",
                  "purpose_type": prepared["purpose_type"],
                  "profile_id": prepared["profile_id"], "turns": turns,
                  "conversation_state": conversation.snapshot(),
                  "rtp_sent": sent, "rtp_received": received,
                  "sip_messages": self.log}
        if args.get("call_id"):
            if not core.SLUG.match(str(args["call_id"])):
                raise ValueError("call_id must be a slug")
            out = core.data_dir() / "output"; out.mkdir(parents=True, exist_ok=True)
            audio = out / f"{args['call_id']}.wav"
            with wave.open(str(audio), "wb") as w:
                w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000)
                w.writeframes(combined)
            transcript = out / f"{args['call_id']}.transcript.json"
            result.update(audio_path=str(audio), transcript_path=str(transcript),
                          duration_seconds=round(len(combined) / 16000, 2),
                          voice=args["voice"], engine=args["engine"])
            transcript.write_text(json.dumps(result, indent=2) + "\n")
        return result

    def call_scripted(self, destination, replies, voice, listen_timeout=8.0,
                      silence=0.8, maximum=30.0):
        """Place a simulated human call: listen first, then reply each turn."""
        with tempfile.TemporaryDirectory() as td:
            rendered = [core._tts_pcm8k(text, voice, Path(td)) for text in replies]
        media = RtpMedia(self.cfg, self.client.local_ip)
        answer = self.client.invite(destination, media.sdp(self.client.local_ip))
        media.connect(answer.body, 10)
        sent = received = 0; heard_packets = []
        if True:
            for pcm in rendered:
                _pcm, n = media.listen(listen_timeout, silence, maximum)
                received += n; heard_packets.append(n)
                sent += media.send_pcm(pcm, pace=False)
            _pcm, n = media.listen(listen_timeout, silence, maximum)
            received += n; heard_packets.append(n)
        self.client.bye(); media.close()
        return {"extension": self.cfg.username, "rtp_sent": sent,
                "rtp_received": received, "ai_turn_packets": heard_packets,
                "sip_messages": self.client.log}

    def close(self):
        self.client.close()
