"""Optional phone-harness control link for HEADLESS-CALLER.

This adapter wraps the external ``phone-harness`` program documented at
https://github.com/phone-harness/phone-harness (README, install.md,
onboarding.md and SKILL.md, read 2026-12-18).  Its documented local
interface is a command named ``phone-harness`` that reads a short Python
script from stdin with helpers already imported.  The helpers used here
are the documented ones: ``ensure_device()``, ``connection_state()``,
``connection_detail()``, ``current_app()``, ``screenshot(path)``,
``screen()``, ``ui()``, ``tap(x, y)``, ``type_text(text)``,
``scroll(direction, amount=...)`` and ``open_app(name)``.  Device state
also uses the documented Android transport check, ``adb devices -l``.
Android is selected explicitly with ``PHONE_HARNESS_PLATFORM=android``;
the Phone Harness Cloud path is never used by this adapter.

CONTROL LINK ONLY -- read this before using it:

* phone-harness moves fingers on the phone screen.  It is not an audio
  link and it is not a phone line.
* Call audio still lives on the phone itself or in HEADLESS-CALLER's
  existing SIP phone <-> program path (``caller/phone_home.py``).
* This adapter creates no number, no mobile service and no PSTN access.
* There are no package blocklists and no supervised-mode gates in
  this adapter: Joshua's instruction is what initiates every action,
  and the link may open and operate any app on the phone -- free
  calling apps from the Play Store (TextNow, Google Voice, Talkatone,
  TextFree), the phone's own dialer, anything installed.
* The ``phone_control_app_call`` operation opens a calling app Joshua
  names, but it never creates an account, never enters credentials,
  never agrees to terms and never completes a signup: it stops at a
  login or signup wall and reports it, because the account is his own
  step.  If the app shows its own dialer with no account in the way,
  it may enter a number and then STOP before the call control -- a
  person taps Call.  Any call placed inside those apps sounds on the
  phone only; this adapter hears none of it.
* It never unlocks a phone, types a PIN/password/2FA code, or changes a
  phone setting.  A locked Android is reported as locked.
* The other call setup action opens HEADLESS-CALLER's own Android app,
  ``com.brokenbored.caller``, so the existing SIP path remains a call
  path.
* Nothing is selected by default.  Until the external command is
  installed and an Android device is connected and authorised, every
  operation reports that state instead of pretending to work.

All subprocess calls use argv lists.  Values interpolated into a
phone-harness helper script are emitted with ``json.dumps`` (or numeric
repr after strict validation), never by shell concatenation.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

BASE = Path(__file__).resolve().parent.parent
HARNESS_COMMAND = "phone-harness"
ADB_COMMAND = "adb"
OWN_PACKAGE = "com.brokenbored.caller"

# Deliberately NO package blocklist (Joshua, 2026-12-18): he never
# asked for one.  His instruction initiates every action, and the
# control link may open and operate any app on the phone, including
# the native dialer and free calling apps from the Play Store.

_PACKAGE_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+$")
_MARKER = "HEADLESS_CALLER_JSON:"
_MAX_TEXT = 500
_MAX_COORD = 10000

SETUP_CHECKLIST = [
    "On the phone, open Settings and turn on Developer options "
    "(About phone: tap Build number seven times).",
    "In Developer options, turn on USB debugging, or Wireless debugging "
    "if the phone and PC share the same WiFi.",
    "Connect the phone and tap Allow when it asks about debugging "
    "from this PC.",
    "Unlock the phone. The program can never type a PIN.",
]


class PhoneControlError(ValueError):
    """A validation, blocklist, readiness or harness failure."""


@dataclass
class CompletedRun:
    returncode: int = 0
    stdout: str = ""
    stderr: str = ""


Runner = Callable[..., Any]


def _default_runner(argv: list[str], input_text: str | None = None,
                    timeout: float = 30.0) -> CompletedRun:
    env = dict(os.environ)
    # Force the desk Android backend: without this, phone-harness could
    # pick a configured default or an attached cloud phone, and this
    # adapter is for Joshua's own phone only.
    env["PHONE_HARNESS_PLATFORM"] = "android"
    env.setdefault("PHONE_HARNESS_NO_UPDATE_CHECK", "1")
    try:
        result = subprocess.run(
            argv, input=input_text, text=True, capture_output=True,
            timeout=timeout, env=env, check=False)
    except FileNotFoundError as e:
        raise PhoneControlError(f"command not found: {argv[0]}") from e
    except subprocess.TimeoutExpired as e:
        raise PhoneControlError(
            f"{argv[0]} timed out after {timeout:g} seconds") from e
    return CompletedRun(result.returncode, result.stdout, result.stderr)


def _coerce_run(result: Any) -> CompletedRun:
    if isinstance(result, CompletedRun):
        return result
    if isinstance(result, dict):
        return CompletedRun(int(result.get("returncode", 0)),
                            str(result.get("stdout", "")),
                            str(result.get("stderr", "")))
    if isinstance(result, (tuple, list)) and len(result) == 3:
        return CompletedRun(int(result[0]), str(result[1]), str(result[2]))
    return CompletedRun(int(getattr(result, "returncode", 0)),
                        str(getattr(result, "stdout", "")),
                        str(getattr(result, "stderr", "")))


def parse_adb_devices(output: str) -> list[dict]:
    """Parse ``adb devices -l`` output into structured device rows."""
    devices = []
    for line in str(output or "").splitlines():
        line = line.strip()
        if not line or line.startswith("List of devices") or line.startswith("*"):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        serial, state = parts[0], parts[1]
        attrs = {}
        for token in parts[2:]:
            if ":" in token:
                key, value = token.split(":", 1)
                attrs[key] = value
        devices.append({"serial": serial, "state": state, **attrs})
    return devices


def parse_harness_payload(stdout: str) -> dict:
    """Extract the JSON payload a wrapper script prints after the marker."""
    text = str(stdout or "")
    idx = text.rfind(_MARKER)
    if idx < 0:
        raise PhoneControlError(
            "phone-harness returned no result marker; output was: "
            + (text.strip()[-500:] or "<empty>"))
    payload_text = text[idx + len(_MARKER):].strip().splitlines()
    if not payload_text:
        raise PhoneControlError("phone-harness returned an empty result")
    try:
        payload = json.loads(payload_text[0])
    except json.JSONDecodeError as e:
        raise PhoneControlError(
            f"phone-harness returned an unreadable result: {e}") from e
    if not isinstance(payload, dict):
        raise PhoneControlError("phone-harness returned a non-object result")
    return payload


def validate_package(package: Any) -> str:
    """Format sanity only -- any real package name is accepted."""
    if not isinstance(package, str):
        raise PhoneControlError("package must be a package-name string")
    pkg = package.strip()
    if not pkg or len(pkg) > 128 or not _PACKAGE_RE.match(pkg):
        raise PhoneControlError(f"invalid package name: {package!r}")
    return pkg


def _validate_coord(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise PhoneControlError(f"{name} must be a number")
    if int(value) != value:
        raise PhoneControlError(f"{name} must be a whole number")
    value = int(value)
    if not 0 <= value <= _MAX_COORD:
        raise PhoneControlError(f"{name} must be between 0 and {_MAX_COORD}")
    return value


def _validate_text(text: Any) -> str:
    if not isinstance(text, str):
        raise PhoneControlError("text must be a string")
    if not text.strip():
        raise PhoneControlError("text must not be empty")
    if len(text) > _MAX_TEXT:
        raise PhoneControlError(f"text is limited to {_MAX_TEXT} characters")
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in text):
        raise PhoneControlError("text must not contain control characters")
    return text


_NUMBER_RE = re.compile(r"^\+?[0-9*#]+$")


def _validate_call_number(number: Any) -> str:
    """Clean a number for the app-call operation -- data sanity only.

    Spaces, dashes and parentheses are stripped; what remains must be
    digits, ``*``, ``#`` and at most one leading ``+``, 3-16 characters.
    """
    if not isinstance(number, str):
        raise PhoneControlError("number must be a string")
    cleaned = re.sub(r"[\s\-()]+", "", number)
    if not cleaned or not _NUMBER_RE.match(cleaned):
        raise PhoneControlError(
            f"invalid phone number: {number!r} (digits, * and # only, "
            "with at most one leading +)")
    if not 3 <= len(cleaned) <= 16:
        raise PhoneControlError(
            "phone number must be 3 to 16 characters after cleaning")
    return cleaned


def _collect_screen_texts(payload: dict) -> list[str]:
    """All visible text strings from a screen() payload, in order."""
    texts: list[str] = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if key in ("text", "content_description",
                           "contentDescription") and isinstance(value, str):
                    if value.strip():
                        texts.append(value.strip())
                else:
                    walk(value)
        elif isinstance(node, (list, tuple)):
            for item in node:
                walk(item)

    walk(payload.get("screen"))
    walk(payload.get("accessibility_tree"))
    seen: list[str] = []
    for text in texts:
        if text not in seen:
            seen.append(text)
    return seen


_SIGNUP_WORDS = ("sign up", "create account", "create your account",
                 "get started", "join now", "sign-up")
_LOGIN_WORDS = ("log in", "login", "sign in", "welcome back",
                "forgot password")
_KEYPAD_LABELS = set("0123456789*#")


def _classify_app_screen(texts: list[str]) -> str:
    """Name the screen a calling app landed on: signup_wall,
    login_wall, dialer, home or unknown -- from its visible text."""
    joined = " ".join(texts).lower()
    if any(word in joined for word in _SIGNUP_WORDS):
        return "signup_wall"
    if any(word in joined for word in _LOGIN_WORDS):
        return "login_wall"
    keypad = {t for t in texts if t in _KEYPAD_LABELS}
    if len(keypad) >= 6 and "call" in joined:
        return "dialer"
    return "home" if texts else "unknown"


def _looks_locked(text: str) -> bool:
    low = str(text or "").lower()
    return any(word in low for word in (
        "locked", "lock screen", "lockscreen", "unlock the phone",
        "unlock it", "pin-locked", "passcode"))


def _script(step: str, body: str) -> str:
    return (
        "# task: HEADLESS-CALLER phone control\n"
        f"# step: {step}\n"
        "import json as _json\n"
        f"{body}\n"
        f"print({_MARKER!r} + _json.dumps(_payload))\n")


def _current_body() -> str:
    """Script fragment that records the foreground app in ``_current``
    (reporting only -- nothing is refused because of it)."""
    return (
        "_current = None\n"
        "try:\n"
        "    _current = current_app()\n"
        "except Exception:\n"
        "    _current = None\n")


class PhoneControl:
    """phone-harness wrapper.  Runner and command lookup are injectable
    so tests never touch a real device."""

    def __init__(self, runner: Runner | None = None,
                 which: Callable[[str], str | None] | None = None,
                 screenshot_dir: str | Path | None = None):
        self._runner = runner or _default_runner
        self._which = which or shutil.which
        if screenshot_dir is None:
            root = Path(os.environ.get("CALLER_DATA_DIR", BASE))
            screenshot_dir = root / "output" / "phone-control"
        self._screenshot_dir = Path(screenshot_dir)

    # ------------------------------------------------------------ plumbing
    def _run(self, argv: list[str], input_text: str | None = None,
             timeout: float = 30.0) -> CompletedRun:
        return _coerce_run(self._runner(list(argv), input_text, timeout))

    def _run_script(self, step: str, body: str,
                    timeout: float = 60.0) -> dict:
        result = self._run([HARNESS_COMMAND], _script(step, body), timeout)
        if result.returncode != 0:
            detail = (result.stderr or result.stdout or "").strip()[-500:]
            raise PhoneControlError(
                f"phone-harness failed (exit {result.returncode})"
                + (f": {detail}" if detail else ""))
        payload = parse_harness_payload(result.stdout)
        if not payload.get("ok", True):
            raise PhoneControlError(str(payload.get("error") or
                                        "phone-harness reported a failure"))
        return payload

    def _adb_devices(self) -> list[dict]:
        result = self._run([ADB_COMMAND, "devices", "-l"], timeout=15)
        if result.returncode != 0:
            raise PhoneControlError(
                "adb devices failed: " + (result.stderr or "").strip()[-300:])
        return parse_adb_devices(result.stdout)

    # -------------------------------------------------------------- status
    def status(self, args: dict | None = None) -> dict:
        base = {
            "capability": "phone-harness",
            "installed": False,
            "adb_available": False,
            "ready": False,
            "selected_by_default": None,
            "control_link_only": True,
            "audio_link": False,
            "phone_line": False,
            "boundary": "Control link only: phone-harness moves fingers "
                        "on the phone screen. Call audio stays on the "
                        "phone or in the existing SIP phone/program path; "
                        "this creates no number, service or PSTN access.",
            "setup_checklist": list(SETUP_CHECKLIST),
        }
        harness_path = self._which(HARNESS_COMMAND)
        if not harness_path:
            return {**base, "state": "not_installed",
                    "reason": "the phone-harness command is not installed "
                              "on this PC",
                    "next_step": SETUP_CHECKLIST[0]}
        base["installed"] = True
        base["harness_path"] = harness_path
        adb_path = self._which(ADB_COMMAND)
        if not adb_path:
            return {**base, "state": "no_device",
                    "reason": "adb is not installed on this PC, so no "
                              "Android device can be reached",
                    "devices": []}
        base["adb_available"] = True
        base["adb_path"] = adb_path
        try:
            devices = self._adb_devices()
        except PhoneControlError as e:
            return {**base, "state": "no_device", "reason": str(e),
                    "devices": []}
        base["devices"] = devices
        authorised = [d for d in devices if d.get("state") == "device"]
        if not authorised:
            seen = devices[0]["state"] if devices else "none"
            hint = ("tap Allow on the phone's USB debugging prompt"
                    if seen == "unauthorized" else
                    "connect the phone and turn on USB or Wireless debugging")
            return {**base, "state": "no_device",
                    "reason": f"no authorised Android device is connected "
                              f"(adb reports: {seen})",
                    "next_step": hint}
        body = (
            "try:\n"
            "    _bounds = ensure_device()\n"
            "    _payload = {'ok': True, 'bounds': _bounds, "
            "'connection_state': connection_state(), "
            "'current_app': current_app()}\n"
            "except Exception as _e:\n"
            "    _state = None\n"
            "    _detail = ''\n"
            "    try:\n"
            "        _state = connection_state()\n"
            "    except Exception:\n"
            "        pass\n"
            "    try:\n"
            "        _detail = connection_detail()\n"
            "    except Exception:\n"
            "        pass\n"
            "    _payload = {'ok': False, 'error': str(_e), "
            "'connection_state': _state, 'detail': _detail}\n")
        try:
            result = self._run([HARNESS_COMMAND],
                               _script("check whether the phone is usable",
                                       body), timeout=30)
            payload = parse_harness_payload(result.stdout)
        except PhoneControlError as e:
            return {**base, "state": "not_ready", "reason": str(e)}
        if payload.get("ok"):
            return {**base, "state": "ready", "ready": True,
                    "bounds": payload.get("bounds"),
                    "connection_state": payload.get("connection_state"),
                    "current_app": payload.get("current_app")}
        detail = " ".join(str(payload.get(k) or "") for k in
                          ("error", "connection_state", "detail"))
        if _looks_locked(detail):
            return {**base, "state": "locked",
                    "reason": "the phone is locked; its owner must unlock "
                              "it -- the harness never types a PIN",
                    "detail": detail.strip()[:500]}
        return {**base, "state": "not_ready",
                "reason": detail.strip()[:500] or
                          "phone-harness could not use the device"}

    def devices(self, args: dict | None = None) -> dict:
        if not self._which(HARNESS_COMMAND):
            return {"state": "not_installed", "devices": [],
                    "reason": "the phone-harness command is not installed "
                              "on this PC"}
        if not self._which(ADB_COMMAND):
            return {"state": "no_device", "devices": [],
                    "reason": "adb is not installed on this PC"}
        devices = self._adb_devices()
        harness_output = ""
        try:
            result = self._run([HARNESS_COMMAND, "android"], timeout=20)
            harness_output = (result.stdout or result.stderr or "").strip()
        except PhoneControlError as e:
            harness_output = str(e)
        authorised = [d for d in devices if d.get("state") == "device"]
        return {"state": "ready" if authorised else "no_device",
                "devices": devices,
                "harness_android_output": harness_output[:4000]}

    # ------------------------------------------------------------- actions
    def screen(self, args: dict | None = None) -> dict:
        args = args or {}
        confidence = args.get("min_confidence", 0.3)
        if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) \
                or not 0 <= float(confidence) <= 1:
            raise PhoneControlError("min_confidence must be between 0 and 1")
        self._screenshot_dir.mkdir(parents=True, exist_ok=True)
        path = self._screenshot_dir / time.strftime("screen-%Y%m%d-%H%M%S.png")
        body = (
            _current_body() +
            f"_path = screenshot({str(path)!r})\n"
            f"_boxes = screen(min_confidence={float(confidence)!r})\n"
            "_tree = None\n"
            "_tree_error = None\n"
            "try:\n"
            "    _tree = ui()\n"
            "except Exception as _e:\n"
            "    _tree_error = str(_e)\n"
            "_payload = {'ok': True, 'screenshot_path': str(_path), "
            "'screen': _boxes, 'accessibility_tree': _tree, "
            "'accessibility_tree_error': _tree_error, "
            "'current_app': _current}\n")
        payload = self._run_script("read the phone screen", body)
        return {"status": "completed", **payload}

    def tap(self, args: dict | None = None) -> dict:
        args = args or {}
        x = _validate_coord(args.get("x"), "x")
        y = _validate_coord(args.get("y"), "y")
        body = (_current_body() +
                f"tap({x}, {y})\n"
                "_payload = {'ok': True, 'tapped': {'x': " + str(x) +
                ", 'y': " + str(y) + "}, 'current_app': _current}\n")
        payload = self._run_script(f"tap at {x}, {y}", body)
        return {"status": "completed", **payload}

    def type_text(self, args: dict | None = None) -> dict:
        args = args or {}
        text = _validate_text(args.get("text"))
        body = (_current_body() +
                f"type_text({json.dumps(text)})\n"
                f"_payload = {{'ok': True, 'typed_characters': {len(text)}, "
                "'current_app': _current}\n")
        payload = self._run_script("type text into the focused field", body)
        return {"status": "completed", **payload}

    def scroll(self, args: dict | None = None) -> dict:
        args = args or {}
        direction = str(args.get("direction") or "").strip().lower()
        if direction not in ("down", "up", "left", "right"):
            raise PhoneControlError(
                "direction must be one of: down, up, left, right")
        amount = args.get("amount", 0.3)
        if isinstance(amount, bool) or not isinstance(amount, (int, float)) \
                or not 0.05 <= float(amount) <= 1.0:
            raise PhoneControlError("amount must be between 0.05 and 1.0")
        body = (_current_body() +
                f"scroll({json.dumps(direction)}, amount={float(amount)!r})\n"
                f"_payload = {{'ok': True, 'scrolled': "
                f"{{'direction': {json.dumps(direction)}, "
                f"'amount': {float(amount)!r}}}, 'current_app': _current}}\n")
        payload = self._run_script(f"scroll {direction}", body)
        return {"status": "completed", **payload}

    def open_app(self, args: dict | None = None) -> dict:
        args = args or {}
        package = validate_package(args.get("package"))
        body = (
            f"_launched = open_app({json.dumps(package)})\n"
            f"_verified = wait_for_app({json.dumps(package)}, timeout=3)\n"
            "_payload = {'ok': True, 'package': " +
            json.dumps(package) + ", 'launched_app_id': _launched, "
            "'foreground_verified': bool(_verified), "
            "'current_app': current_app()}\n")
        payload = self._run_script(f"open app {package}", body)
        return {"status": "completed", **payload}

    def call_setup(self, args: dict | None = None) -> dict:
        """Open HEADLESS-CALLER's own app on the phone.

        This places no call and answers none.  It only brings our own
        app to the front so the existing SIP phone <-> program path is
        what gets used.
        """
        args = args or {}
        status = self.status()
        if status.get("state") != "ready":
            raise PhoneControlError(
                f"phone is not ready for call setup "
                f"(state: {status.get('state')}): {status.get('reason')}")
        opened = self.open_app({"package": OWN_PACKAGE})
        return {"status": "completed", "action": "opened_own_app",
                "package": OWN_PACKAGE, "opened": opened,
                "call_placed": False, "call_answered": False,
                "next_step": "Use the HEADLESS-CALLER app on the phone "
                             "and the program on the PC as before: calls "
                             "run on the existing SIP phone/program path "
                             "with the fixed AI/recording disclosure. "
                             "This control action does not place or "
                             "answer a call, and the AI is not on any "
                             "native-dialer audio path (there is none)."}


    def app_call(self, args: dict | None = None) -> dict:
        """Open a calling app Joshua names and set up a call in it.

        Opens the app, reads the screen it lands on and reports it
        honestly -- login wall, signup wall, dialer, home or unknown.
        It never creates an account, enters credentials or agrees to
        terms: at a login/signup wall it stops and reports the wall.
        If the app's own dialer is showing with no account in the way,
        it enters the number and STOPS before the call control: a
        person taps Call.  Any call placed in the app sounds on the
        phone only; this adapter hears none of it.
        """
        args = args or {}
        package = validate_package(args.get("package"))
        number = _validate_call_number(args.get("number"))
        status = self.status()
        if status.get("state") != "ready":
            raise PhoneControlError(
                f"phone is not ready for an app call "
                f"(state: {status.get('state')}): {status.get('reason')}")
        opened = self.open_app({"package": package})
        screen = self.screen({})
        texts = _collect_screen_texts(screen)
        screen_state = _classify_app_screen(texts)
        result = {
            "status": "completed", "action": "app_call_setup",
            "package": package, "number": number,
            "opened": opened, "screen_state": screen_state,
            "screen_text": texts[:12],
            "screenshot_path": screen.get("screenshot_path"),
            "number_entered": False, "call_tapped": False,
            "account_created": False, "credentials_entered": False,
            "boundary": "The program created no account, entered no "
                        "credentials and agreed to no terms. Any call "
                        "placed in this app is on the phone's own "
                        "service; its audio stays on the phone and the "
                        "program hears none of it.",
        }
        if screen_state == "dialer":
            try:
                self.type_text({"text": number})
                result["number_entered"] = True
                result["next_step"] = (
                    "number entered, ready for a person to tap call -- "
                    "the program stopped before the call control")
            except PhoneControlError as e:
                result["number_entry_error"] = str(e)
                result["next_step"] = (
                    "the app's dialer is showing but the number could "
                    "not be entered from here; the screen text above "
                    "says what the app is showing")
        elif screen_state in ("login_wall", "signup_wall"):
            result["next_step"] = (
                "the app wants an account first. Signing up or logging "
                "in is Joshua's own step -- the program stopped at "
                "this wall and entered nothing")
        else:
            result["next_step"] = (
                "the app opened on the screen described above; no "
                "dialer was showing, so no number was entered")
        return result


# ------------------------------------------------------------- module API
_default_control: PhoneControl | None = None


def get_default_control() -> PhoneControl:
    global _default_control
    if _default_control is None:
        _default_control = PhoneControl()
    return _default_control


def set_default_control(control: PhoneControl | None) -> None:
    """Test seam: swap the control object the module-level OPS use."""
    global _default_control
    _default_control = control


def phone_control_status(a: dict | None = None) -> dict:
    return get_default_control().status(a)


def phone_control_devices(a: dict | None = None) -> dict:
    return get_default_control().devices(a)


def phone_control_screen(a: dict | None = None) -> dict:
    return get_default_control().screen(a)


def phone_control_tap(a: dict | None = None) -> dict:
    return get_default_control().tap(a)


def phone_control_type(a: dict | None = None) -> dict:
    return get_default_control().type_text(a)


def phone_control_scroll(a: dict | None = None) -> dict:
    return get_default_control().scroll(a)


def phone_control_open_app(a: dict | None = None) -> dict:
    return get_default_control().open_app(a)


def phone_control_call_setup(a: dict | None = None) -> dict:
    return get_default_control().call_setup(a)


def phone_control_app_call(a: dict | None = None) -> dict:
    return get_default_control().app_call(a)
