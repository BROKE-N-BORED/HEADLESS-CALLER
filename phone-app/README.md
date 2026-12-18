# HEADLESS-CALLER — phone app

Joshua's own WiFi phone, one system with the PC program. Native Android
(plain Java + Android Views, minSdk 26, zero external dependencies), built
for a Galaxy A16 5G on WiFi. Not a clone of anyone's branding; the glass
look is ours.

**This is not a 911 replacement.** Emergency numbers (911/112/999/988) are
blocked in the app and again on the PC server, and the app says so on the
first screen. When the program calls for you it always says it is an AI and
that the call is recorded — that is fixed in the program, and this app has
no switch for it.

## How Joshua uses it

1. Install the APK, open it, allow microphone and notifications.
2. **Pair with my PC** — open the program on the PC (same WiFi), tap
   *Find my PC*, type the 6-digit code the PC shows, tap *Pair*. That is
   the whole setup: the app receives its own login and sets itself up.
   (If discovery finds nothing, paste the PC's pairing text instead. There
   is no camera QR scanner in v1 — zero dependencies was worth more.)
3. First screen from then on: your number (or *Get my number*), whether the
   program is online, **Call program**, and a keypad. The program can ring
   this phone too, labelled "Your program".
4. **Get my number** — nothing is pre-picked:
   - *I already have a number or SIP login* (any standard SIP provider;
     the Dec 16 hunt in `../NUMBER-ROUTES.md` found no current free US
     number - Callcentric/IPComms free DIDs are discontinued): enter
     server/username/password/number
     once, the app configures itself.
   - *Get a cheap SignalWire number*: enter space/project/token once, pick
     an area code, see real numbers and the price, and only an explicit
     **Buy this number** confirmation can spend anything. The app then
     creates the SIP login, sets send-as, points inbound at it, and shares
     the line with your paired PC so the program uses the same number.
   - *Test mode* is a clearly labelled fake 555-01xx number for trying the
     screens. It cannot call anyone and never pretends to be real.
5. On a call: mute, speaker, keypad (real DTMF), hang up, and
   **Ask program to call me** when the PC is paired (queues a program
   callback; a live call is not moved in v1).

No terminal, no SIP settings to learn, no ports or transports to choose.

## What is real in the code

- **SIP softphone core** (`core/`, pure Java, no Android): REGISTER with
  MD5/SHA-256 digest (qop=auth), refresh and reconnect with backoff,
  outgoing INVITE with 401/407 challenge, incoming INVITE with 180/200/603,
  ACK/BYE/CANCEL, REFER, OPTIONS/NOTIFY, one call at a time. Two lines at
  once: the PC program and the outside line.
- **Wire match with the PC**: SIP over TCP, digest REGISTER/INVITE,
  extensions, passive RTP/TCP listener the server relay connects to,
  RFC 4571 framing, PCMU 0 + telephone-event 101,
  `m=audio <port> TCP/RTP/AVP 0 101`.
- **Carrier mode**: SIP over UDP with retransmission (or TCP if the provider
  says so), RTP/UDP, symmetric RTP for home NAT, RFC 4733 DTMF.
- **Audio**: AudioRecord/AudioTrack, 8 kHz, mu-law in code (byte-matched to
  Python `audioop`), 20 ms frames, voice-communication path.
- **Pairing** (`core/PairingClient.java`, one file, tolerant parsing):
  UDP broadcast discovery on 5062, 6-digit code, pasted JSON payload,
  `POST /pair`, `GET /status`, `POST /line`, `POST /handoff`.
- **Providers** (`core/CarrierProviders.java`): clean interface, existing-SIP
  provider, SignalWire (official REST checked 2026-12-16: number search,
  purchase, SIP endpoint with caller_id/send_as, inbound routing), mock.
  A bought number is saved before any later step, so a failure can never
  buy twice — the screen offers "Finish setting it up" instead.
- **Secure storage**: Android Keystore AES-GCM for pairing, line, provider
  keys, pending provisioning and the call log. Credentials never log.
- **Foreground service** with quiet status notification, incoming-call
  notification with full-screen intent where Android allows it, ringtone,
  Answer/Decline actions.

## Proven

- `bash run-tests.sh` — **40 checks, all passing** on a plain JVM: mu-law
  vectors from Python `audioop`, digest cross-checked with Python hashlib,
  SIP/SDP/RTP/JSON, emergency blocking, pairing payloads, mock provider
  purchase guard, plus a loopback drive against a fake PC server
  (verified digest REGISTER, INVITE challenge, RTP/TCP audio both ways,
  RFC 4733 DTMF, BYE, incoming call, remote hangup).
- `bash tests/run-real-server-test.sh` — **passed against the real
  `caller/wifi_server.py`**: two Java endpoints registered, phone called
  program through the actual server relay, audio flowed both ways, the
  server recorded the call WAV, hangup propagated.
- **APK built and signature-verified** in this VM (`build-apk.sh`, aapt2 +
  d8 + apksigner, no Gradle daemon): `build/headless-caller-phone-debug.apk`,
  package `com.brokenbored.caller`, minSdk 26, target 34. The Gradle project
  and a GitHub Actions workflow are also here; on push the workflow file
  must be copied to the **repo root** `.github/workflows/build-apk.yml`
  (GitHub ignores nested ones) — its paths are already written for root.
  No Gradle wrapper is included; Actions installs Gradle 8.7 itself.

## Unproven — said plainly

- **Never run on Joshua's phone yet.** No real-PC/phone verdict, no real
  LAN call, no screen ever seen. The APK is a debug build.
- Pairing/control reconciled with the built PC server: pair token stored
  in Keystore and sent to `/line` and `/handoff`. **Live-call transfer is
  not in v1** (server has no REFER): "Ask program to call me" queues a
  program callback, the server reports `live_call_transferred:false`, and
  the app says so and keeps you on your call — it never fakes a transfer.
- **SignalWire has never been run against a live account.** Endpoints and
  fields are from their official docs; newer Spaces may want the Fabric
  subscriber form of SIP credential, and the exact SIP domain is shown in
  their dashboard (the app accepts an override). Search may not return a
  price, so the app shows the $0.50/month list price checked Dec 15, 2026,
  labelled as such, and says their current price counts. Inbound routing
  failure is reported, not hidden.
- No real carrier call: NAT audio, provider quirks, PCMU acceptance, caller
  ID, and billing are all unproven. No TLS/SIPS, SRTP, STUN/TURN, video,
  call waiting, voicemail, SMS, or contacts (call log only) in v1.
- Cancelling an unanswered home call sends CANCEL, which the current PC
  server ignores; the phone ends locally and cleans up if the call is
  answered late.
- Android background limits are real: full-screen intent and microphone
  access depend on the phone's Android version and permissions; the
  foreground service and heads-up notification are the fallback.

## Layout

```
app/src/main/java/com/brokenbored/caller/
  MainActivity.java   screens (home, call, pair, number, log)
  PhoneService.java   registration, ringing, hand-off, line sync
  AndroidAudio.java   AudioRecord/AudioTrack
  SecureStore.java    Keystore AES-GCM
  Ui.java             the glass
  core/               pure Java: SipEngine, MediaSession, SipMessage,
                      Digest, Sdp, MuLaw, MiniJson, Destinations,
                      PairingClient, CarrierProviders, NetHttp, ...
tests/                JVM tests + real-server test
run-tests.sh          core tests, no SDK
build-apk.sh          manual debug APK (dev VM)
.github/workflows/    Actions build (copy to repo root on push)
```
