"""Dynamic, profile-driven phone conversation engine.

A call is a conversation, not a script dumped on answer.  This module keeps
the state of what has actually been said, waits for the other party, gives
context before asking for anything, and branches on their real reply.

Outbound and inbound are different navigation paths.  Profile source files
are indexed as call memory and pulled only when the conversation reaches a
point where a detail is appropriate or necessary; they are never read out
up front.  Unknown questions are not guessed: a decision belonging to the
person represented is relayed to them, and a public factual question may be
looked up during a hold when the profile and runtime explicitly configure
that route.

Disclosure is deliberately not profile data.  There is no setting or field
here that can remove the brief AI/recording disclosure, and the engine never
claims to be human.
"""
from __future__ import annotations

import json
import math
import os
import re
import struct
import subprocess
import threading
import time
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from difflib import SequenceMatcher
from pathlib import Path

DISCLOSURE = "I'm an AI assistant, and this call's recorded"
STOP = {
    "a", "an", "and", "are", "as", "at", "be", "but", "by", "can", "could",
    "did", "do", "does", "for", "from", "have", "has", "how", "i", "in",
    "is", "it", "me", "of", "on", "or", "that", "the", "this", "to", "was",
    "we", "what", "when", "where", "who", "with", "would", "you", "your",
    "please", "tell", "know", "need", "get", "got", "there", "their",
}
QUESTION_START = re.compile(
    r"^\s*(what|when|where|who|whom|whose|why|how|can|could|do|does|did|"
    r"is|are|was|were|will|would|have|has|should|may)\b", re.I)
PRICE = re.compile(
    r"(\$\s*\d|\b\d+(?:\.\d+)?\s*(?:dollars?|bucks)\b|"
    r"\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"fifteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred)"
    r"(?:[ -](?:one|two|three|four|five|six|seven|eight|nine|ten|twenty|"
    r"thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred))*\s+dollars?\b)", re.I)


def _tokens(text: str) -> set[str]:
    words = re.findall(r"[a-z0-9][a-z0-9'-]*", str(text).lower())
    out = set()
    for w in words:
        w = w.strip("'-")
        if len(w) > 2 and w not in STOP:
            out.add(w)
            # Small, predictable stem so codes/code and prices/price meet.
            if w.endswith("s") and len(w) > 4:
                out.add(w[:-1])
    return out


def _sentence(text: str) -> str:
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    return text if not text or text[-1] in ".!?" else text + "."


def _has(text: str, *phrases: str) -> bool:
    low = " " + re.sub(r"[^a-z0-9']+", " ", str(text).lower()).strip() + " "
    return any((" " + p.lower().strip() + " ") in low or p.lower() in str(text).lower()
               for p in phrases)


def index_sources(sources: list) -> list[dict]:
    """Chunk shareable profile files/facts for use during a call.

    The caller is responsible for passing shareable material only.  Each
    chunk stays small enough to speak naturally instead of dumping a file.
    """
    chunks = []
    for source in sources or []:
        if isinstance(source, str):
            name, text = "profile source", source
        else:
            name = str(source.get("name") or "profile source")
            text = str(source.get("text") or source.get("extracted_text") or "")
        pieces = []
        for block in re.split(r"\n+", text):
            block = block.strip(" \t-#")
            if not block:
                continue
            pieces.extend(s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", block)
                          if s.strip())
        for i, piece in enumerate(pieces):
            # Keep a labelled line together, but never index a spoken wall.
            for j in range(0, len(piece), 280):
                chunk = piece[j:j + 280].strip()
                if chunk:
                    chunks.append({"source": name, "chunk": i, "text": chunk,
                                   "keywords": sorted(_tokens(chunk))})
    return chunks


class SourceMemory:
    def __init__(self, sources: list | None = None, chunks: list | None = None):
        self.chunks = chunks if chunks is not None else index_sources(sources or [])
        self.uses = []

    def search(self, query: str, minimum: float = 1.0) -> dict | None:
        wanted = _tokens(query)
        if not wanted:
            return None
        best, best_score = None, 0.0
        for chunk in self.chunks:
            words = set(chunk.get("keywords") or _tokens(chunk["text"]))
            hits = wanted & words
            # Speech recognition is imperfect; a close word still counts,
            # but at less than an exact source hit.
            fuzzy = {w for w in wanted - hits if any(
                SequenceMatcher(None, w, x).ratio() >= 0.78 for x in words)}
            if not hits and not fuzzy:
                continue
            # Exact identifiers/codes matter more than ordinary overlap.
            score = sum(3.0 if re.search(r"\d", w) else 1.0 for w in hits)
            score += 0.7 * len(fuzzy) + len(hits) / max(1, len(wanted))
            if score > best_score:
                best, best_score = chunk, score
        if best is None or best_score < minimum:
            return None
        result = {**best, "score": round(best_score, 2), "query": query}
        self.uses.append({"source": best["source"], "text": best["text"],
                          "query": query, "score": result["score"]})
        return result


# --------------------------------------------------------- hold relay queue

def _data_dir() -> Path:
    return Path(os.environ.get("CALLER_DATA_DIR", Path(__file__).resolve().parent.parent))


def _queue_path() -> Path:
    p = _data_dir(); p.mkdir(parents=True, exist_ok=True)
    return p / "hold-questions.json"


_QUEUE_LOCK = threading.Lock()


def _load_queue() -> list:
    p = _queue_path()
    try:
        data = json.loads(p.read_text()) if p.exists() else []
    except (json.JSONDecodeError, OSError):
        data = []
    return data if isinstance(data, list) else []


def _save_queue(items: list) -> None:
    p = _queue_path()
    tmp = p.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(items, indent=2) + "\n")
    tmp.chmod(0o600)
    tmp.replace(p)


def hold_question_create(question: str, context: dict) -> dict:
    item = {"id": uuid.uuid4().hex[:16], "status": "pending",
            "question": question, "call_context": context,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "answer": None, "answered_at": None}
    with _QUEUE_LOCK:
        items = _load_queue(); items.append(item); _save_queue(items)
    return item


def hold_question_list(args: dict | None = None) -> dict:
    args = args or {}
    with _QUEUE_LOCK:
        items = _load_queue()
    if args.get("status"):
        items = [i for i in items if i.get("status") == args["status"]]
    return {"questions": items, "pending": sum(i.get("status") == "pending" for i in items)}


def hold_question_answer(args: dict) -> dict:
    qid, answer = str(args.get("id") or ""), str(args.get("answer") or "").strip()
    if not qid or not answer:
        raise ValueError("id and answer are required")
    with _QUEUE_LOCK:
        items = _load_queue()
        for item in items:
            if item["id"] == qid:
                if item["status"] != "pending":
                    raise ValueError("that hold question is no longer pending")
                item.update(status="answered", answer=answer,
                            answered_at=datetime.now(timezone.utc).isoformat())
                _save_queue(items)
                return {"status": "answered", "question": item}
    raise ValueError("hold question not found")


def hold_question_get(qid: str) -> dict | None:
    with _QUEUE_LOCK:
        return next((i for i in _load_queue() if i["id"] == qid), None)


def hold_question_expire(qid: str) -> None:
    with _QUEUE_LOCK:
        items = _load_queue()
        for item in items:
            if item["id"] == qid and item["status"] == "pending":
                item["status"] = "timed-out"
        _save_queue(items)


def hold_audio_pcm(kind: str, seconds: float) -> bytes:
    """Locally generated hold audio at 8 kHz: silence, soft tone, or music."""
    n = max(0, int(8000 * seconds))
    if kind == "silence" or n == 0:
        return b"\x00" * (n * 2)
    if kind not in ("tone", "music"):
        raise ValueError("hold audio must be silence, tone, or music")
    notes = (261.63, 329.63, 392.00, 329.63) if kind == "music" else (220.0,)
    frames = []
    for i in range(n):
        t = i / 8000
        freq = notes[int(t // 1.2) % len(notes)]
        # Gentle fades keep this in the background, not a test beep.
        envelope = min(1.0, t / 0.15, max(0.0, (seconds - t) / 0.15))
        value = int(1800 * envelope * (math.sin(2 * math.pi * freq * t)
                                       + 0.25 * math.sin(2 * math.pi * freq * 2 * t)))
        frames.append(struct.pack("<h", max(-32768, min(32767, value))))
    return b"".join(frames)


def sanitise_public_query(question: str, prepared: dict) -> str:
    """Remove represented-person/profile details before any web lookup."""
    query = str(question)
    private = [prepared.get("caller_name"), prepared.get("represented_name"),
               prepared.get("business_name"), prepared.get("context_summary")]
    private += list((prepared.get("context") or {}).values())
    private += prepared.get("shareable_facts") or []
    for value in sorted((str(v) for v in private if v), key=len, reverse=True):
        query = re.sub(re.escape(value), " ", query, flags=re.I)
        # Also remove distinctive profile words if speech recognition split
        # or reordered the exact phrase.
        for word in _tokens(value):
            if len(word) >= 4 or re.search(r"\d", word):
                query = re.sub(rf"\b{re.escape(word)}\b", " ", query, flags=re.I)
    query = re.sub(r"\b[\w.+-]+@[\w.-]+\b", " ", query)
    query = re.sub(r"\b(?:\+?1[-. ]?)?\(?\d{3}\)?[-. ]\d{3}[-. ]\d{4}\b", " ", query)
    query = re.sub(r"\b[A-HJ-NPR-Z0-9]{17}\b", " ", query, flags=re.I)  # VIN-shaped
    return re.sub(r"\s+", " ", query).strip(" ?.")


def online_lookup(question: str, prepared: dict, config: dict) -> dict | None:
    """Use an explicitly configured $0 endpoint or command; no default/key.

    Endpoint contract: GET with ``q`` and JSON ``{answer, source_url}``.
    Command contract: an argv list containing ``{query}`` and the same JSON
    on stdout.  Anything without a source URL is refused.
    """
    if not config or config.get("enabled") is not True:
        return None
    query = sanitise_public_query(question, prepared)
    if len(_tokens(query)) < 2:
        return None
    timeout = float(config.get("lookup_timeout_seconds") or 8)
    data = None
    if config.get("endpoint"):
        endpoint = str(config["endpoint"])
        if not re.match(r"https?://", endpoint):
            raise ValueError("online lookup endpoint must be http or https")
        joiner = "&" if "?" in endpoint else "?"
        url = endpoint + joiner + urllib.parse.urlencode({"q": query})
        req = urllib.request.Request(url, headers={"Accept": "application/json",
                                                    "User-Agent": "OpenSourceCaller/0.3"})
        with urllib.request.urlopen(req, timeout=timeout) as response:
            data = json.loads(response.read(200_000))
    elif config.get("command"):
        command = config["command"]
        if not isinstance(command, list) or not command or not all(isinstance(x, str) for x in command):
            raise ValueError("online lookup command must be an argv list")
        argv = [x.replace("{query}", query) for x in command]
        run = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
        if run.returncode:
            return None
        data = json.loads(run.stdout)
    else:
        return None
    if isinstance(data, dict) and isinstance(data.get("results"), list) and data["results"]:
        data = data["results"][0]
    if not isinstance(data, dict):
        return None
    answer = str(data.get("answer") or data.get("snippet") or "").strip()
    source_url = str(data.get("source_url") or data.get("url") or "").strip()
    if not answer or not re.match(r"https?://", source_url):
        return None
    return {"answer": _sentence(answer[:360]), "source_url": source_url,
            "title": data.get("title"), "query": query}


class ConversationEngine:
    def __init__(self, prepared: dict, phraser=None):
        self.p = prepared
        self.phraser = phraser
        self.direction = prepared.get("direction") or "outbound"
        self.profile = prepared.get("conversation") or {}
        self.purpose_type = prepared.get("purpose_type")
        self.purpose = (self.profile.get("purpose_types") or {}).get(self.purpose_type, {})
        self.path = {**(self.profile.get(self.direction) or {}),
                     **(self.purpose.get(self.direction) or {})}
        self.memory = SourceMemory(chunks=prepared.get("source_index") or [])
        self.questions = list(self.path.get("questions") or prepared.get("questions") or [])
        self.phase = "waiting-for-greeting" if self.direction == "outbound" else "new"
        self.done = False
        self.context_given = False
        self.current_question = None
        self.question_index = 0
        self.asked, self.answers, self.collected = [], {}, {}
        self.branches, self.history = [], []
        self.callback = None
        self.negotiation_attempts = 0
        self.clarifications = 0
        self.silences = 0
        self.request = None
        self.inbound_context = {}
        self.awaiting_field = None
        self.hold = None
        self.online_sources = []
        self._last_heard = ""

    # ---------------------------------------------------------- utilities
    def snapshot(self) -> dict:
        return {"direction": self.direction, "purpose_type": self.purpose_type,
                "phase": self.phase, "done": self.done,
                "context_given": self.context_given,
                "current_question": self.current_question,
                "asked": list(self.asked), "answers": dict(self.answers),
                "collected": dict(self.collected),
                "inbound_context": dict(self.inbound_context),
                "branches": list(self.branches), "callback": self.callback,
                "source_uses": list(self.memory.uses),
                "online_sources": list(self.online_sources),
                "hold": self.hold}

    def _turn(self, text: str, action: str, *, done=False, source=None, **extra) -> dict:
        self.done = done
        turn = {"text": _sentence(text) if not text.rstrip().endswith("?") else text.strip(),
                "action": action, "done": done, "source": source, **extra}
        if self.phraser and action not in ("hold",):
            try:
                candidate = self.phraser(dict(turn), self.snapshot(), self._last_heard)
            except Exception:
                candidate = None
            if candidate and self._safe_phrasing(candidate, turn):
                turn["text"] = candidate.strip()
                turn["phrased_by"] = "local-model"
            else:
                turn["phrased_by"] = "deterministic"
        self.history.append({"speaker": "ai", "text": turn["text"], "action": action})
        turn["state"] = self.snapshot()
        return turn

    @staticmethod
    def _safe_phrasing(candidate: str, original: dict) -> bool:
        text, low = str(candidate).strip(), str(candidate).lower()
        if not text or len(text) > 420 or "\n" in text:
            return False
        if _has(low, "i am human", "i'm human", "not an ai", "real person"):
            return False
        if original["action"] in ("greeting", "inbound-greeting", "identity"):
            if "ai" not in low or "record" not in low:
                return False
        if original.get("source"):
            return original["source"]["text"].lower() in low
        if original["text"].rstrip().endswith("?") and "?" not in text:
            return False
        return True

    def _greeting_word(self, heard: str = "") -> str:
        low = heard.lower()
        for word in ("morning", "afternoon", "evening"):
            if f"good {word}" in low:
                return f"Good {word}"
        chosen = str(self.p.get("time_of_day") or "").lower()
        if chosen in ("morning", "afternoon", "evening"):
            return f"Good {chosen}"
        hour = datetime.now().hour
        return "Good morning" if hour < 12 else "Good afternoon" if hour < 17 else "Good evening"

    def _identity(self) -> str:
        name = self.p.get("assistant_name")
        return f"I'm {name}, an AI assistant" if name else "I'm an AI assistant"

    def _close(self, lead: str = "") -> dict:
        self.phase = "closed"
        closing = self.path.get("closing") or self.p.get("closing") or "Thanks for your time. Goodbye."
        text = " ".join(x for x in (_sentence(lead), _sentence(closing)) if x)
        return self._turn(text, "close", done=True)

    def _is_question(self, text: str) -> bool:
        return bool(QUESTION_START.search(text or "") or "?" in (text or "")
                    or _has(text, "what about", "how about", "tell me"))

    def _decision_question(self, text: str) -> bool:
        low = text.lower()
        return bool(re.search(
            r"\b(approve|authori[sz]e|agree|accept|book|schedule it|pay|deposit|"
            r"leave it|drop it off|bring it in|sign|commit|decide|want us to|"
            r"should we|can (?:he|she|they|you)|will (?:he|she|they|you))\b", low))

    def _public_factual(self, text: str) -> bool:
        if self._decision_question(text):
            return False
        return bool(re.search(
            r"\b(what (?:is|does|are)|when (?:is|does|do)|where (?:is|are)|"
            r"how (?:much is|many|long|does)|deadline|threshold|regulation|law|"
            r"recall|hours|meaning|mean|requirement|required|effective|change|"
            r"official|public|website|address|phone number)\b", text.lower()))

    def _context_answer(self, query: str) -> str | None:
        wanted = _tokens(query)
        for key, value in (self.p.get("context") or {}).items():
            if _tokens(key.replace("_", " ")) & wanted or key.lower() in query.lower():
                return f"The {key.replace('_', ' ')} is {value}."
        return None

    def _unknown(self, question: str, resume_phase: str) -> dict:
        lookup = self.profile.get("online_lookup") or {}
        kind = "online" if (lookup.get("enabled") is True
                            and self._public_factual(question)) else "relay"
        self.branches.append(f"unknown-question-{kind}")
        self.phase = "on-hold"
        self.hold = {"kind": kind, "question": question,
                     "resume_phase": resume_phase, "status": "waiting"}
        if kind == "online":
            line = ("That's a good question, and I don't want to guess. "
                    "Can I put you on hold for just a moment while I look that up?")
        else:
            who = self.p.get("represented_name") or self.p.get("caller_name") or "them"
            line = (f"I don't want to guess on that. Can I put you on hold for "
                    f"just a moment while I check with {who}?")
        return self._turn(line, "hold", hold=dict(self.hold))

    def resume_hold(self, answer: str | None, online: dict | None = None) -> dict:
        hold = self.hold or {}
        self.phase = hold.get("resume_phase") or "conversation"
        if online:
            self.online_sources.append(online)
            self.hold = {**hold, "status": "answered-online", "online": online}
            lead = f"Thanks for holding. I found this: {online['answer']}"
        elif answer:
            self.hold = {**hold, "status": "answered", "answer": answer}
            lead = f"Thanks for holding. {_sentence(answer)}"
        else:
            self.hold = {**hold, "status": "timed-out"}
            self.branches.append("hold-timeout-callback")
            self.phase = "taking-callback"
            return self._turn(
                "Thanks for holding. I couldn't get a confirmed answer, and I "
                "don't want to guess. What's the best number and time for a callback?",
                "hold-timeout")
        # Return to the unanswered purpose of the call, if there is one.
        if self.direction == "outbound" and self.current_question:
            return self._turn(f"{lead} So, back to this: {self.current_question}",
                              "hold-resume")
        if self.direction == "inbound":
            return self._turn(f"{lead} What else can I help with?", "hold-resume")
        return self._turn(lead, "hold-resume")

    def _answer_back(self, heard: str, resume_phase: str) -> dict | None:
        if _has(heard, "who is this", "who's this", "are you human", "are you a robot",
                "are you an ai", "is this a robot", "real person"):
            self.branches.append("identity-question")
            who = self.p.get("represented_name") or self.p.get("caller_name")
            suffix = f" I'm calling on behalf of {who}." if self.direction == "outbound" and who else ""
            return self._turn(
                f"Fair question. {self._identity()}, and this call's recorded.{suffix} "
                "Is now an okay time?", "identity")
        context = self._context_answer(heard)
        if context:
            self.branches.append("question-back-context")
            tail = f" {self.current_question}" if self.current_question else ""
            return self._turn(context + tail, "answer-from-context")
        source = self.memory.search(heard)
        if source:
            self.branches.append("question-back-source")
            tail = f" So, {self.current_question[0].lower() + self.current_question[1:]}" \
                if self.current_question else ""
            return self._turn(f"Yep, I've got that here. {_sentence(source['text'])}{tail}",
                              "answer-from-source", source=source)
        if self._is_question(heard):
            return self._unknown(heard, resume_phase)
        return None

    # ------------------------------------------------------------- start
    def start(self) -> dict | None:
        if self.direction == "outbound":
            return None  # They answered; let them greet us first.
        self.phase = "listening"
        business = self.p.get("business_name") or self.p.get("profile_name") or "there"
        return self._turn(
            f"{self._greeting_word()}, {business}. {self._identity()}, and "
            "this call's recorded. How can I help you?", "inbound-greeting")

    def respond(self, heard: str) -> dict:
        heard = re.sub(r"\s+", " ", str(heard or "")).strip()
        self._last_heard = heard
        self.history.append({"speaker": "other", "text": heard})
        if self.phase == "taking-callback":
            self.callback = heard or "message requested"
            self.branches.append("callback-taken")
            return self._close("Got it, thank you. I'll pass that along exactly as you said it.")
        if not heard:
            self.silences += 1
            if self.direction == "outbound" and self.phase == "waiting-for-greeting" and self.silences == 1:
                return self._outbound_greeting("Hello?")
            if self.silences >= 2:
                return self._close("Sounds like I may have lost you, so I'll let you go.")
            return self._turn("Sorry, I didn't catch that. Could you say it again?", "clarify")
        self.silences = 0
        return self._outbound(heard) if self.direction == "outbound" else self._inbound(heard)

    # ----------------------------------------------------------- outbound
    def _outbound_greeting(self, heard: str) -> dict:
        self.phase = "greeted"
        who = self.p.get("represented_name") or self.p.get("caller_name")
        ask = " How are you doing?" if self.path.get("ask_how_are_you", True) else " Is now an okay time?"
        return self._turn(
            f"{self._greeting_word(heard)}! {self._identity()} calling on behalf "
            f"of {who}, and this call's recorded.{ask}", "greeting")

    def _special(self, heard: str) -> dict | None:
        low = heard.lower()
        if _has(low, "leave a message", "after the tone", "voicemail", "not available to take"):
            self.branches.append("voicemail")
            message = self.path.get("voicemail_message")
            if message:
                self.phase = "closed"
                return self._turn(message, "voicemail", done=True)
            return self._close("No problem, I won't leave a message.")
        if re.search(r"\bpress (?:one|two|three|four|five|\d)\b|\bfor .{0,30}press\b|"
                     r"\bmain menu\b", low):
            self.branches.append("menu")
            self.phase = "menu"
            selection = self.path.get("menu_selection")
            return self._turn("Thanks, I'll follow the menu.", "menu",
                              dtmf=str(selection) if selection else "")
        if _has(low, "wrong number", "doesn't work here", "no longer here"):
            self.branches.append("wrong-number")
            return self._close("I'm sorry about that, and thanks for letting me know.")
        if _has(low, "we're busy", "we are busy", "really busy", "bad time", "call back",
                "callback", "try again later", "in the middle of"):
            self.branches.append("busy")
            when = re.search(r"\b(?:after|around|at|tomorrow|later|monday|tuesday|"
                             r"wednesday|thursday|friday)\b.*", heard, re.I)
            if when and not _has(low, "call back later"):
                self.callback = heard
                return self._close(f"Of course. I'll note that: {heard.rstrip('.')}.")
            self.phase = "asking-callback-time"
            return self._turn("Of course, I don't want to keep you. When would be a better time?",
                              "busy")
        if _has(low, "hold on", "wait a minute", "one moment", "let me transfer",
                "transfer you", "put you through", "talk to service", "someone else"):
            self.branches.append("redirect-or-transfer")
            self.phase = "waiting-after-redirect"
            return self._turn("Of course, take your time. I'll hold here.", "redirect")
        if _has(low, "goodbye", "got to go", "have to go", "not interested", "stop calling"):
            self.branches.append("other-party-close")
            return self._close("Understood. Thanks for your time.")
        return None

    def _context_and_first_ask(self, heard: str) -> dict:
        self.context_given = True
        self.phase = "conversation"
        lead = ""
        if _has(heard, "good", "fine", "doing well", "all right", "alright", "great"):
            lead = "Glad to hear it. "
        elif _has(heard, "sure", "go ahead", "how can i help", "what can i do", "yes"):
            lead = "Thanks. "
        summary = _sentence(self.p.get("context_summary"))
        offer = self.path.get("source_offer")
        if offer and self.memory.chunks:
            summary += " " + _sentence(offer)
        if not self.questions:
            return self._turn(lead + "So, " + summary, "context")
        self.current_question = self.questions[0]
        self.question_index = 1
        self.asked.append(self.current_question)
        return self._turn(f"{lead}So, {summary} {self.current_question}", "context-then-ask")

    def _next_question(self, acknowledgement: str) -> dict:
        while self.question_index < len(self.questions):
            question = self.questions[self.question_index]
            self.question_index += 1
            # Do not ask for a fee they just gave us.  Keep only the part
            # that is still genuinely unanswered.
            if self.collected.get("prices") and re.search(r"\b(fee|price|cost)\b", question, re.I):
                heard = " ".join(self.answers.values()).lower()
                if "credit" in question.lower() and "credit" not in heard:
                    question = "Is any of that credited toward the repair?"
                else:
                    continue
            self.current_question = question
            self.asked.append(self.current_question)
            return self._turn(f"{acknowledgement} {self.current_question}", "follow-up")
        self.current_question = None
        return self._close(acknowledgement)

    def _outbound(self, heard: str) -> dict:
        if self.phase == "asking-callback-time":
            self.callback = heard
            self.branches.append("callback-time")
            return self._close(f"Perfect, I'll note {heard.rstrip('.')}.")
        special = self._special(heard)
        if special:
            return special
        if self.phase == "waiting-for-greeting":
            return self._outbound_greeting(heard)
        if self.phase == "menu":
            # A person has picked up after the menu; start like a person.
            self.phase = "waiting-for-greeting"
            return self._outbound_greeting(heard)
        if self.phase == "waiting-after-redirect":
            self.branches.append("reintroduced-after-redirect")
            if not self.context_given:
                return self._outbound_greeting(heard)
            self.phase = "conversation"
            tail = f" {self.current_question}" if self.current_question else ""
            return self._turn(f"Hi, thanks. {self._identity()}, and this call's recorded. "
                              f"We were just talking through this.{tail}", "after-redirect")
        if self.phase == "greeted":
            answered = self._answer_back(heard, "greeted") if (
                self._is_question(heard) and not _has(
                    heard, "how can i help", "what can i do", "what's this about",
                    "what is this about", "how are you")) else None
            if answered:
                # Identity/source answers do not skip context on the next turn.
                return answered
            return self._context_and_first_ask(heard)

        # Questions back come before treating a reply as an answer.
        if self._is_question(heard) and not PRICE.search(heard):
            answered = self._answer_back(heard, "conversation")
            if answered:
                return answered

        low = heard.lower()
        if _has(low, "can't quote", "cannot quote", "won't quote", "no prices over",
                "not over the phone", "have to see it", "need to see it", "can't give a price",
                "cannot give a price", "no estimate"):
            self.branches.append("price-refused")
            if self.negotiation_attempts == 0:
                self.negotiation_attempts += 1
                prompt = self.path.get("negotiation_prompt") or (
                    "I understand you can't promise a repair price sight unseen. "
                    "Is there a starting diagnostic fee or a range you can share, "
                    "without committing to the final repair?")
                return self._turn(prompt, "negotiation")
            if self.current_question:
                self.answers[self.current_question] = heard
                self.current_question = None
            return self._next_question("That's fair, I appreciate you explaining it.")

        if self.current_question:
            self.answers[self.current_question] = heard
            self.collected.setdefault("replies", []).append(heard)
            answered_question, self.current_question = self.current_question, None
            if PRICE.search(heard):
                self.branches.append("price-given")
                self.collected.setdefault("prices", []).append(heard)
                ack = "Okay, thank you, I've got that noted."
            elif re.search(r"\b(?:monday|tuesday|wednesday|thursday|friday|saturday|"
                           r"tomorrow|appointment|available|opening)\b", low):
                self.branches.append("scheduling")
                self.collected.setdefault("scheduling", []).append(heard)
                ack = ("Thanks, I've got that time noted. I won't lock anything in "
                       "without approval.")
            elif _has(low, "email", "mail", "send it", "address"):
                self.branches.append("mailing-info")
                ack = "Got it, thank you."
            else:
                ack = "Okay, that helps."
            return self._next_question(ack)

        if self._is_question(heard):
            return self._answer_back(heard, "conversation") or self._unknown(heard, "conversation")
        return self._close("Got it, thank you.")

    # ------------------------------------------------------------ inbound
    def _required_fields(self) -> list[dict]:
        fields = self.path.get("required_context") or []
        out = []
        for field in fields:
            out.append(field if isinstance(field, dict) else
                       {"key": str(field), "prompt": f"Could I get the {field}?"})
        return out

    def _collect_inbound(self, heard: str) -> None:
        if self.awaiting_field and heard:
            self.inbound_context[self.awaiting_field] = heard
            self.awaiting_field = None
        for field in self._required_fields():
            key = field["key"]
            if key in self.inbound_context:
                continue
            patterns = field.get("patterns") or []
            keywords = field.get("keywords") or []
            if any(re.search(p, heard, re.I) for p in patterns) or \
                    any(k.lower() in heard.lower() for k in keywords):
                self.inbound_context[key] = heard

    def _inbound(self, heard: str) -> dict:
        special = self._special(heard)
        if special and special["action"] in ("close",):
            return special
        if self.request is None:
            self.request = heard
            self.branches.append("inbound-request")
        was_awaiting = self.awaiting_field
        self._collect_inbound(heard)

        missing = [f for f in self._required_fields()
                   if f["key"] not in self.inbound_context]
        if missing:
            field = missing[0]
            self.awaiting_field = field["key"]
            self.phase = "collecting-context"
            self.branches.append(f"missing-{field['key']}")
            lead = "Sure, I can help with that. " if not was_awaiting else "Thanks. "
            return self._turn(lead + field.get("prompt", f"Could I get the {field['key']}?"),
                              "ask-missing-context")

        self.phase = "conversation"
        # A fresh question after context is answered from memory/hold.  The
        # original request is answered only now that context is complete.
        query = heard if (self._is_question(heard) and not was_awaiting) else self.request
        if query:
            source = self.memory.search(query)
            if source:
                self.branches.append("inbound-source-answer")
                self.request = ""  # answered; later turns are new conversation
                return self._turn(
                    f"Thanks, that gives me what I need. {_sentence(source['text'])} "
                    "Would you like me to take a callback number, or is there anything else?",
                    "answer-from-source", source=source)
            if not was_awaiting or query == self.request:
                # Do not invent a quote/fact just because context is complete.
                if _has(query, "price", "cost", "fee", "quote", "how much"):
                    self.branches.append("inbound-no-supported-quote")
                    self.request = ""
                    return self._turn(
                        "Thanks, that gives me what I need. I don't have a supported "
                        "price I can quote from here, so I won't guess. What's the "
                        "best number for a callback?", "take-callback")
                return self._unknown(query, "conversation")
        if _has(heard, "thank", "that's all", "that is all", "goodbye", "bye"):
            return self._close("You're welcome.")
        if re.search(r"\b\d{3}[-. ]?\d{3}[-. ]?\d{4}\b", heard):
            self.callback = heard
            return self._close("Perfect, I've got that noted.")
        return self._turn("Got it. Is there anything else I can help with?", "follow-up")
