"""phone-harness adapter tests: stubbed runner only.

No real adb device, no network, no phone-harness installation and no
real device action: every subprocess the adapter would run is captured
by StubRunner and answered from canned output.  What is proven here is
parsing, validation, script construction, the app-call flow, the CLI
dispatch table and MCP registration -- never a real phone.
"""
import asyncio, json, subprocess, sys, tempfile
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
PY = str(BASE / ".venv" / "bin" / "python")
sys.path.insert(0, str(BASE))
from caller import phone_control  # noqa: E402
from caller.phone_control import (CompletedRun, PhoneControl,
                                  PhoneControlError, parse_adb_devices,
                                  parse_harness_payload)

PASSED = []


def ok(name):
    PASSED.append(name)
    print("ok -", name)


def payload_run(payload):
    return CompletedRun(0, "some harness noise\n"
                        + phone_control._MARKER + json.dumps(payload) + "\n")


class StubRunner:
    def __init__(self, handler):
        self.handler, self.calls = handler, []

    def __call__(self, argv, input_text=None, timeout=30.0):
        self.calls.append((list(argv), input_text, timeout))
        return self.handler(list(argv), input_text)


def which_for(*installed):
    return lambda name: f"/stub/bin/{name}" if name in installed else None


ADB_ONE = ("List of devices attached\n"
           "R9X1234567 device product:a16 model:SM_A166U "
           "device:a16 transport_id:3\n")
ADB_NONE = "List of devices attached\n"


def status_control(device_output, harness_payload):
    def handle(argv, script):
        if argv[0] == "adb":
            return CompletedRun(0, device_output)
        assert argv == ["phone-harness"] and "ensure_device" in script
        return payload_run(harness_payload)
    runner = StubRunner(handle)
    return PhoneControl(runner=runner, which=which_for("phone-harness", "adb")), runner


def test_status_not_installed():
    runner = StubRunner(lambda a, s: (_ for _ in ()).throw(AssertionError()))
    control = PhoneControl(runner=runner, which=which_for())
    result = control.status()
    assert result["state"] == "not_installed" and result["ready"] is False
    assert result["selected_by_default"] is None and not runner.calls
    ok("status: not installed, nothing run")


def test_status_no_device():
    control, _ = status_control(ADB_NONE, {"ok": True})
    result = control.status()
    assert result["state"] == "no_device" and result["devices"] == []
    control2, _ = status_control(
        "List of devices attached\nR9X1 unauthorized transport_id:1\n",
        {"ok": True})
    assert control2.status()["state"] == "no_device"
    ok("status: installed but no authorised device")


def test_status_locked():
    control, _ = status_control(ADB_ONE, {
        "ok": False, "connection_state": "locked",
        "error": "Android is locked; unlock the phone to continue"})
    result = control.status()
    assert result["state"] == "locked" and result["ready"] is False
    ok("status: device locked")


def test_status_ready():
    control, _ = status_control(ADB_ONE, {
        "ok": True, "bounds": {"x": 0, "y": 0, "w": 1080, "h": 2400},
        "connection_state": "ready", "current_app": "com.example.notes"})
    result = control.status()
    assert result["state"] == "ready" and result["ready"] is True
    assert result["devices"][0]["serial"] == "R9X1234567"
    assert result["devices"][0]["model"] == "SM_A166U"
    assert result["audio_link"] is False and result["phone_line"] is False
    ok("status: ready, with parsed device row")


def test_parse_helpers():
    devices = parse_adb_devices(
        "List of devices attached\n"
        "abc123 device product:p model:M device:d transport_id:1\n"
        "def456 offline transport_id:2\n"
        "ghi789 unauthorized transport_id:3\n\n")
    assert [d["state"] for d in devices] == ["device", "offline", "unauthorized"]
    assert devices[0]["model"] == "M"
    payload = parse_harness_payload(
        'noise\nHEADLESS_CALLER_JSON:{"ok": true, "n": 1}\n')
    assert payload == {"ok": True, "n": 1}
    try:
        parse_harness_payload("no marker here")
        raise AssertionError("payload without marker accepted")
    except PhoneControlError:
        pass
    ok("adb + harness payload parsing")


def action_control(current="com.example.notes"):
    def handle(argv, script):
        assert argv == ["phone-harness"], argv
        if "read the foreground app" in script:
            return payload_run({"ok": True, "current_app": current})
        if "screenshot(" in script:
            return payload_run({"ok": True, "screenshot_path": "/tmp/x.png",
                                "screen": [{"text": "Hello"}],
                                "accessibility_tree": [{"text": "Hello"}],
                                "accessibility_tree_error": None,
                                "current_app": current})
        if "tap(" in script:
            return payload_run({"ok": True, "tapped": {"x": 120, "y": 240},
                                "current_app": current})
        if "type_text(" in script:
            return payload_run({"ok": True, "typed_characters": 5,
                                "current_app": current})
        if "scroll(" in script:
            return payload_run({"ok": True, "scrolled":
                                {"direction": "down", "amount": 0.5},
                                "current_app": current})
        raise AssertionError("unexpected script: " + script[:200])
    runner = StubRunner(handle)
    control = PhoneControl(runner=runner,
                           which=which_for("phone-harness", "adb"),
                           screenshot_dir=tempfile.mkdtemp())
    return control, runner


def test_tap_type_scroll_construction():
    control, runner = action_control()
    result = control.tap({"x": 120, "y": 240})
    assert result["status"] == "completed"
    script = runner.calls[-1][1]
    assert runner.calls[-1][0] == ["phone-harness"]
    assert "tap(120, 240)" in script

    tricky = 'He said "hi" \\ bye'
    control.type_text({"text": tricky})
    script = runner.calls[-1][1]
    assert f"type_text({json.dumps(tricky)})" in script

    control.scroll({"direction": "down", "amount": 0.5})
    script = runner.calls[-1][1]
    assert 'scroll("down", amount=0.5)' in script
    ok("tap/type/scroll argv + script construction")


def test_screen_result():
    control, _ = action_control()
    result = control.screen({})
    assert result["screenshot_path"] == "/tmp/x.png"
    assert result["screen"][0]["text"] == "Hello"
    assert result["accessibility_tree"][0]["text"] == "Hello"
    ok("screen: screenshot + text + accessibility tree")


def test_validation():
    control, runner = action_control()
    bad_calls = [
        lambda: control.tap({"x": -1, "y": 0}),
        lambda: control.tap({"x": 0, "y": 10001}),
        lambda: control.tap({"x": 1.5, "y": 0}),
        lambda: control.tap({"x": True, "y": 0}),
        lambda: control.tap({"y": 0}),
        lambda: control.type_text({"text": ""}),
        lambda: control.type_text({"text": "x" * 501}),
        lambda: control.type_text({"text": "bad\x00text"}),
        lambda: control.scroll({"direction": "sideways"}),
        lambda: control.scroll({"direction": "down", "amount": 2}),
        lambda: control.open_app({"package": "not a package"}),
        lambda: control.open_app({"package": ""}),
    ]
    for call in bad_calls:
        try:
            call()
            raise AssertionError("invalid input accepted")
        except PhoneControlError:
            pass
    assert not runner.calls, runner.calls
    ok("validation bounds, nothing reaches the runner")


def any_app_control():
    def handle(argv, script):
        if argv[0] == "adb":
            return CompletedRun(0, ADB_ONE)
        if "open_app(" in script:
            return payload_run({"ok": True, "package": "x",
                                "launched_app_id": "x",
                                "foreground_verified": True,
                                "current_app": "x"})
        raise AssertionError("unexpected call: " + str(argv))
    runner = StubRunner(handle)
    return PhoneControl(runner=runner,
                        which=which_for("phone-harness", "adb")), runner


def test_any_app_opens():
    # No blocklist (Joshua, 2026-12-18): free calling apps and the
    # native dialer open like any other app.
    control, _ = any_app_control()
    for package in ("com.textnow", "com.google.android.apps.googlevoice",
                    "com.talkatone.www", "com.pinger.textfree",
                    "com.pinger.textfree.call", "com.google.android.dialer",
                    "com.android.dialer", "com.samsung.android.dialer"):
        result = control.open_app({"package": package})
        assert result["foreground_verified"] is True, package
    ok("no blocklist: calling apps + native dialer open")


def test_foreground_never_refused():
    for current in ("com.textnow", "com.google.android.dialer"):
        control, runner = action_control(current=current)
        result = control.tap({"x": 10, "y": 10})
        assert result["status"] == "completed"
        assert "tap(10, 10)" in runner.calls[-1][1]
    ok("no foreground refusal: tap works in calling/dialer apps")


def open_control():
    def handle(argv, script):
        if argv[0] == "adb":
            return CompletedRun(0, ADB_ONE)
        if "ensure_device" in script:
            return payload_run({"ok": True, "connection_state": "ready",
                                "current_app": "com.android.launcher",
                                "bounds": {"x": 0, "y": 0, "w": 1, "h": 1}})
        if "open_app(" in script:
            return payload_run({"ok": True,
                                "package": "com.brokenbored.caller",
                                "launched_app_id": "com.brokenbored.caller",
                                "foreground_verified": True,
                                "current_app": "com.brokenbored.caller"})
        raise AssertionError("unexpected call: " + str(argv))
    runner = StubRunner(handle)
    return PhoneControl(runner=runner,
                        which=which_for("phone-harness", "adb")), runner


def test_open_app_and_call_setup():
    control, runner = open_control()
    result = control.open_app({"package": "com.brokenbored.caller"})
    assert result["foreground_verified"] is True
    assert 'open_app("com.brokenbored.caller")' in runner.calls[-1][1]

    # No supervised gate (Joshua, 2026-12-18): his instruction is the
    # initiation, so call setup runs with no flag at all.
    result = control.call_setup({})
    assert result["call_placed"] is False and result["call_answered"] is False
    assert result["package"] == "com.brokenbored.caller"
    ok("open own app + call setup, no supervised flag")


def app_call_control(texts, package="com.textnow"):
    def handle(argv, script):
        if argv[0] == "adb":
            return CompletedRun(0, ADB_ONE)
        if "ensure_device" in script:
            return payload_run({"ok": True, "connection_state": "ready",
                                "current_app": "com.android.launcher",
                                "bounds": {"x": 0, "y": 0, "w": 1, "h": 1}})
        if "open_app(" in script:
            return payload_run({"ok": True, "package": package,
                                "launched_app_id": package,
                                "foreground_verified": True,
                                "current_app": package})
        if "screenshot(" in script:
            return payload_run({"ok": True, "screenshot_path": "/tmp/x.png",
                                "screen": [{"text": t} for t in texts],
                                "accessibility_tree": None,
                                "accessibility_tree_error": None,
                                "current_app": package})
        if "type_text(" in script:
            return payload_run({"ok": True, "typed_characters": 13,
                                "current_app": package})
        raise AssertionError("unexpected script: " + script[:200])
    runner = StubRunner(handle)
    control = PhoneControl(runner=runner,
                           which=which_for("phone-harness", "adb"),
                           screenshot_dir=tempfile.mkdtemp())
    return control, runner


def test_app_call_login_wall():
    control, runner = app_call_control(
        ["Welcome back", "Log in", "Email", "Password", "Forgot password"])
    result = control.app_call({"package": "com.textnow",
                               "number": "+1 (302) 555-0123"})
    assert result["screen_state"] == "login_wall"
    assert result["number"] == "+13025550123"
    assert result["number_entered"] is False
    assert result["call_tapped"] is False
    assert result["account_created"] is False
    assert not any("type_text(" in (c[1] or "") for c in runner.calls)
    ok("app call: login wall reported, nothing entered")


def test_app_call_signup_wall():
    control, runner = app_call_control(
        ["Create your account", "Sign up free", "Get started"])
    result = control.app_call({"package": "com.textnow",
                               "number": "3025550123"})
    assert result["screen_state"] == "signup_wall"
    assert result["number_entered"] is False
    assert not any("type_text(" in (c[1] or "") for c in runner.calls)
    ok("app call: signup wall reported, nothing entered")


def test_app_call_dialer_enters_number():
    control, runner = app_call_control(
        ["Enter number", "1", "2", "3", "4", "5", "6", "7", "8", "9",
         "*", "0", "#", "Call"])
    result = control.app_call({"package": "com.textnow",
                               "number": "+1 (302) 555-0123"})
    assert result["screen_state"] == "dialer"
    assert result["number_entered"] is True
    assert result["call_tapped"] is False
    typed = [c[1] for c in runner.calls if "type_text(" in (c[1] or "")]
    assert len(typed) == 1 and 'type_text("+13025550123")' in typed[0]
    assert not any("tap(" in (c[1] or "") for c in runner.calls)
    ok("app call: dialer -> number entered, stops before Call")


def test_app_call_validation():
    runner = StubRunner(lambda a, s: (_ for _ in ()).throw(AssertionError()))
    control = PhoneControl(runner=runner,
                           which=which_for("phone-harness", "adb"))
    bad = [
        {"package": "com.textnow", "number": "call me"},
        {"package": "com.textnow", "number": ""},
        {"package": "com.textnow", "number": "12"},
        {"package": "com.textnow", "number": "1" * 17},
        {"package": "com.textnow", "number": None},
        {"package": "com.textnow", "number": 42},
        {"package": "not a package", "number": "3025550123"},
        {"package": "com.textnow"},
        {"number": "3025550123"},
    ]
    for args in bad:
        try:
            control.app_call(args)
            raise AssertionError(f"invalid app_call accepted: {args}")
        except PhoneControlError:
            pass
    assert not runner.calls
    ok("app call: number/package validation before the runner")


def test_devices_operation():
    def handle(argv, script):
        if argv[0] == "adb":
            return CompletedRun(0, ADB_ONE)
        assert argv == ["phone-harness", "android"]
        return CompletedRun(0, "Known phones: desk Android")
    runner = StubRunner(handle)
    control = PhoneControl(runner=runner,
                           which=which_for("phone-harness", "adb"))
    result = control.devices()
    assert result["state"] == "ready" and len(result["devices"]) == 1
    assert "desk Android" in result["harness_android_output"]
    ok("devices operation")


def test_ops_dispatch():
    control, _ = status_control(ADB_ONE, {
        "ok": True, "bounds": {}, "connection_state": "ready",
        "current_app": None})
    phone_control.set_default_control(control)
    try:
        from caller.core import OPS
        for name in ("phone_control_status", "phone_control_devices",
                     "phone_control_screen", "phone_control_tap",
                     "phone_control_type", "phone_control_scroll",
                     "phone_control_open_app", "phone_control_call_setup",
                     "phone_control_app_call"):
            assert name in OPS, name
        result = OPS["phone_control_status"]({})
        assert result["state"] == "ready"
    finally:
        phone_control.set_default_control(None)
    ok("CLI OPS dispatch for all 9 operations")


def test_cli_json():
    r = subprocess.run([PY, str(BASE / "caller_cli.py"),
                        "phone_control_status"],
                       input=b"{}", capture_output=True, cwd=BASE)
    out = json.loads(r.stdout or b"{}")
    assert r.returncode == 0, (out, r.stderr.decode())
    assert out["state"] in ("not_installed", "no_device", "locked",
                            "ready", "not_ready"), out
    assert out["control_link_only"] is True
    ok("CLI JSON: phone_control_status runs end to end")


async def _mcp_names():
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    params = StdioServerParameters(command=PY,
                                   args=[str(BASE / "caller_mcp.py")],
                                   cwd=str(BASE))
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            return [t.name for t in (await session.list_tools()).tools]


def test_mcp_registration():
    names = asyncio.run(_mcp_names())
    for name in ("phone_control_status", "phone_control_devices",
                 "phone_control_screen", "phone_control_tap",
                 "phone_control_type", "phone_control_scroll",
                 "phone_control_open_app", "phone_control_call_setup",
                 "phone_control_app_call"):
        assert name in names, (name, names)
    assert len(names) == 41, len(names)
    print("mcp tools total:", len(names))
    ok("MCP registration for all 9 operations, 41 tools total")


def main():
    test_status_not_installed()
    test_status_no_device()
    test_status_locked()
    test_status_ready()
    test_parse_helpers()
    test_tap_type_scroll_construction()
    test_screen_result()
    test_validation()
    test_any_app_opens()
    test_foreground_never_refused()
    test_open_app_and_call_setup()
    test_app_call_login_wall()
    test_app_call_signup_wall()
    test_app_call_dialer_enters_number()
    test_app_call_validation()
    test_devices_operation()
    test_ops_dispatch()
    test_cli_json()
    test_mcp_registration()
    print(json.dumps({"phone_control_checks_passed": len(PASSED),
                      "checks": PASSED}, indent=2))


if __name__ == "__main__":
    main()
