# HEADLESS-CALLER

Open-source headless caller (dynamic conversations + our WiFi system).

Original tool built on free/open-source pieces: Python SIP + RTP/PCMU,
Piper TTS, faster-whisper STT, ffmpeg, optional local Ollama dialog, and the
official MCP Python library. Hard $0. No signups, accounts, keys, or secrets
are included. Source only for now — no release or installer.

## Architecture — the profile is the home

A call profile holds everything call-specific: script (user-written,
template, or generated draft), attached sources/references, rules
(must-ask / may-answer / never-share / never-agree), approval limits,
contact + business hours + time zone, scheduling/retries/no-answer/busy/
voicemail preferences, IVR/DTMF/hold/transfer/turn-taking instructions,
shareable vs private facts and attachments, handoff/connect-user
condition, separate outbound/inbound conversation paths, purpose rules,
source-use, hold/relay and online-lookup rules, voice/model/language choices
(all null by default — nothing selected), and what results to collect.
Credential fields are rejected in profiles outright. AI/recording disclosure
is fixed engine behaviour, not profile data: there is no field or setting to
turn it off, and the caller never claims to be human.

The headless engine only executes/enforces the chosen profile and stores
call history, audio, and transcript. These are not separate disconnected
systems.

**WiFi/IP transport is ours; reaching real phone numbers still requires a
provider account/number.** WiFi calling is just SIP + RTP over an IP network,
and that part is now implemented here. But open-source software is not itself
a phone line: a lawful SIP provider/trunk account and a number it assigns are
what connect that IP call to an ordinary shop number. No provider, account,
number, transport, voice, model, or profile is selected by default. This is
not TextNow automation or reverse engineering, and there is no spoofing,
toll-fraud, impersonation, bulk dialling, or undisclosed-recording feature:
the From identity is always the account username, emergency numbers are
blocked, and the caller discloses AI + recording/transcription up front.

## WiFi SIP provider mode (`caller/sip_provider.py`)

Standard SIP account support, so any lawful SIP account/trunk chosen later
can plug into the same profiles, CLI JSON, and MCP tools:

- REGISTER with digest auth (401), INVITE/ACK/BYE with digest auth
  (401 WWW-Authenticate and 407 Proxy-Authenticate, qop=auth, MD5/SHA-256),
  Contact/Record-Route dialog target, provisional responses.
- SDP PCMU (G.711 u-law) + RFC 4733 telephone-event DTMF; RTP audio both
  ways, paced 20 ms packets when chosen, TTS out, STT back, WAV +
  transcript + structured answers saved.
- SIP over TCP or UDP and media as rtp-udp (normal providers) or rtp-tcp
  (RFC 4571 framing), each chosen explicitly in the runtime config.
- One explicitly authorised call at a time: `lawful_account_confirmed` and
  `destination_authorized` must both be true. No retries or commitments.

Credentials come from runtime only — `CALLER_SIP_HOST`, `CALLER_SIP_PORT`,
`CALLER_SIP_TRANSPORT`, `CALLER_SIP_DOMAIN`, `CALLER_SIP_USERNAME`,
`CALLER_SIP_PASSWORD`, `CALLER_SIP_MEDIA_TRANSPORT` (optional
`CALLER_SIP_AUTH_USERNAME`), or a private 0600 JSON file named by
`CALLER_SIP_CONFIG`. They never appear in code, fixtures, profiles, results,
transcripts, or logs (only SIP start lines are logged).

## Interfaces (any AI can use either)

1. CLI, JSON in/out: `.venv/bin/python caller_cli.py <operation>` with a
   JSON object on stdin.
2. Real MCP stdio server: `.venv/bin/python caller_mcp.py` (27 tools)

Operations: profile_create/list/get/update/delete/validate,
attachment_add/list/get/remove, script_generate, script_set, prepare_call,
run_internal_test, sip_provider_status, sip_provider_register,
sip_provider_call, hold_question_list, hold_question_answer, history_list,
history_delete, destination_check, status, plus the WiFi server operations.

Attachments: text/Markdown/JSON extracted locally; text PDFs via
`pdftotext`; images/PDFs stored with SHA-256 and metadata. No OCR engine
is installed on this VM (no tesseract), so images carry user/AI-supplied
`extracted_text`/`notes` — that boundary is reported in the metadata, not
faked. Attachments and facts are private unless explicitly `shareable`;
prepared calls and generated scripts include shareable material only.

Script generation: deterministic $0 draft, or local Ollama with an
explicitly chosen model. Drafts are editable and never auto-approved.

## Verified tests (2026-12-15)

`tests/test_sip_provider.py` — local mock SIP registrar/provider on
127.0.0.1 only, synthetic profile and destination, runtime-generated
credentials passed by environment only (asserted absent from stdout,
transcript, and profile). MCP REGISTER (401 digest, verified by the mock),
then a CLI profile-driven call: REGISTER 401 digest, INVITE 407 digest,
ACK, RFC 4733 DTMF "1" received by the mock, 879 RTP PCMU packets sent /
314 received, BYE 200, STT heard the mock's "$150" diagnostic fee, 26.8 s
WAV. Emergency SIP destination blocked; a profile carrying a password field
rejected. 21 MCP tools.
Audio: `output/mock-sip-provider.wav`
Transcript: `output/mock-sip-provider.transcript.json`

`tests/test_e2e.py` (rerun after the extension, exit 0) — synthetic
auto-shop profile only, no real person, vehicle, VIN, or phone number. It
created/updated/deleted profiles, attached a synthetic diagnostic report +
private file + PNG, generated and edited a script, proved private content
stayed out of the prepared call, blocked 911, ran a profile-driven internal
call (1,734 RTP packets, 38.11 s WAV, STT heard every turn), and exercised
the MCP server.
Audio: `output/synthetic-auto-shop.wav`
Transcript: `output/synthetic-auto-shop.transcript.json`

Transport honesty: this VM sandbox blocks UDP sendto (EPERM, probed), so the
proven paths here are SIP over TCP + RTP over TCP (RFC 4571) on 127.0.0.1.
SIP/UDP and RTP/UDP code is implemented for normal providers but unproven in
this sandbox, and no real provider, PBX, NAT traversal (STUN/TURN), TLS/SIPS,
or PSTN call has been tested.

## Proven vs unproven / roadmap inside the profile model

Proven: profile/attachment/script CRUD, shareable-private separation,
credential-free profiles, dynamic greeting/context handling, loopback SIP/RTP, mock-provider REGISTER/INVITE
digest auth + ACK/BYE + DTMF + two-way RTP PCMU over TCP, TTS, STT,
transcript + structured answers, history, CLI + MCP.

Unproven: any real provider account or phone number, SIP/UDP and RTP/UDP in
this sandbox, NAT traversal, TLS/SIPS, provider-specific quirks, live
barge-in/latency and real human turn-taking (the call loop is turn-based:
speak, then listen to silence), hold/transfer/voicemail behaviour on a real
line, Ollama dialog in provider mode (implemented; verified runs used the
dynamic deterministic engine). Stored in the profile but not yet executed: hours/time
zones, scheduling/retries, no-answer/busy policy, human handoff,
do-not-call list checks, duplicate-call
prevention, retention/export policy, tool-server auth, cost/minute tracking,
optional GUI later (headless first).

## Our own WiFi-calling system (the permanent centre)

Joshua's correction, 2026-12-15: WiFi calling is the permanent solution;
a phone bridge was only context/an idea, not the main product.

`caller/wifi_server.py` is our SIP server on the PC: extensions/accounts
on our own network (HA1 hash only, private 0600 file, passwords runtime
only), digest-authenticated REGISTER, INVITE routing between registered
WiFi/IP endpoints, a media relay that records every call server-side to
WAV, emergency extensions/destinations blocked, nothing selected by
default. `caller/wifi_endpoint.py` is a softphone endpoint. The AI caller
is just another extension, using the existing profiles, TTS/STT,
transcript, CLI JSON and MCP (25 tools: wifi_extension_create/list,
wifi_server_status/serve added). Outside telephone numbers use the
standard trunk plug-in (`caller/sip_provider.py`) with a lawful provider
account/number. Phone-bridge routes in `PROVEN-OPTIONS.md` remain an
optional adapter only; no bridge code is centred or required.

Verified `tests/test_wifi_system.py` on 127.0.0.1: extensions 100 (AI)
and 200 (endpoint) created and registered with digest auth, AI called
200 profile-driven, 870 RTP packets one way and 339 back through the
server relay, server recorded 1,209 packets / 24.11 s WAV, AI transcript
heard the simulated $150 fee, CLI + MCP exercised, no password stored.

Unproven: UDP transport in the server (sandbox blocks UDP sendto),
ordinary third-party softphone compatibility, NAT/internet exposure,
TLS/SIPS, concurrent-call load, human live turn-taking/barge-in, and any
real trunk or outside number. Test on a real LAN next.

## Dynamic conversations, source memory, hold and lookup

`caller/conversation.py` is the conversation engine. A profile carries
separate outbound and inbound paths and editable purpose rules for pricing
or inquiry, scheduling, negotiation, follow-up, and mailing/information;
no purpose, voice, model, hold style, or lookup route is selected by default.

Outbound waits for the other party's greeting, responds to it, asks how they
are doing, waits again, then gives context before the first ask. Inbound
answers as the called party, listens first, and asks for missing context
before quoting or answering. State tracks what was asked, answered and
collected, and replies branch on questions back, busy/call-back, transfers
or redirects, menus, voicemail, price given or refused, negotiation,
scheduling, identity questions, silence, and graceful closes. A local Ollama
model may phrase a turn when explicitly chosen, inside deterministic
guardrails; unavailable or unsafe model output falls back to the dynamic
state engine.

Shareable source files and facts are indexed in small chunks as call memory.
A detail is pulled only when asked or when the conversation reaches it;
whole files are not dumped and private material never enters a prepared
call. Unknowns are not guessed. A represented-person decision goes on polite
hold (silence, soft tone, or locally generated music, with check-ins) and the
exact question plus call context enters the pending queue exposed by CLI/MCP
`hold_question_list` and `hold_question_answer`. Timeout returns politely
and takes a callback/message.

A public factual question may instead use an explicitly configured hard-$0
lookup endpoint or argv command during the hold. Nothing is configured by
default and no key belongs in code. Profile/personal details are stripped
from the query, a source URL is required and recorded, decisions still relay
to the person, and lookup failure falls back to relay/callback.

Disclosure is fixed engine behaviour, not a profile field or setting: the
greeting naturally says the caller is an AI assistant and the call is
recorded, and identity questions are answered truthfully.

Voice used in the verified runs: the only local voice installed here, Piper
`en_US-lessac-medium`, tuned to length scale 1.06, noise 0.56, width 0.72,
and 0.18 s sentence silence, with short turns, contractions, spoken trouble
codes, and natural gaps. It is still a local synthetic voice, not a human
recording.

Verified 2026-12-15 by `tests/test_dynamic_conversation.py` (exit 0), real
RTP plus STT on 127.0.0.1 only: WiFi outbound auto shop (67.75 s AI WAV,
3,241-packet server recording) waited, greeted, gave vehicle context, pulled
trouble codes from `diagnostic-report.md` only when asked, left unused
mileage unspoken, then followed the price reply; WiFi inbound (36.09 s,
1,672-packet server recording) refused to quote from "I need diagnostic
prices" until year/make/model and problem were collected. Busy/call-back,
price-refused negotiation, hold with music/check-in and a CLI-supplied relay
answer, hold timeout/callback, and mock online lookup with recorded source
URL all passed. Existing `test_e2e.py`, `test_sip_provider.py`, and
`test_wifi_system.py` also passed after fixing a WiFi relay socket timeout
that could drop a quiet turn.

Still unproven: a real human, real LAN/provider/PSTN call, live barge-in
while the AI is speaking, real online search provider, Ollama phrasing in a
live call (no local server was running for the verified runs), and how the
tuned Piper voice sounds to Joshua.
