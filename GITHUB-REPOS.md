# GitHub repos that make WiFi/internet phone calls

Checked 2026-12-15 on GitHub itself: repository searches, then the actual README, docs, or code for each serious repo below. Stars and last-push dates are from GitHub that day. No signup, no calls, no personal information submitted.

## Answer to the key question

**No. No repo found rings an ordinary US phone number with no provider account, no SIM, and no payment.**

Every serious repo is one of three things:

1. **The brain/switch** (AI agent, PBX, SIP server) — its own docs say to connect a carrier, SIP trunk, or Twilio/Telnyx/Plivo account to reach real numbers.
2. **App-to-app only** — free because it never enters the phone network; it rings its own installed app or SIP account, not a phone number.
3. **A SIM gateway** — real numbers work, but through an active SIM/carrier line in a phone or modem you already have.

Open source gives us the software for free. None of it supplies the phone-network connection, a real number, or termination.

## AI phone callers / voice agents

| Repo | Stars / last push / license | What it does | What its own docs require for a real number |
|---|---:|---|---|
| [pipecat-ai/pipecat](https://github.com/pipecat-ai/pipecat) | 17,825 / 2026-12-15 / BSD-2-Clause | Real-time voice agent framework; web, local, phone | Phone examples are Twilio, Telnyx, Plivo, Exotel, Vonage, Genesys, Daily PSTN/SIP. Twilio example: “Twilio: Handles phone call routing and audio transport.” Local Ollama/Whisper/Piper can avoid AI keys, not the phone provider. |
| [livekit/agents](https://github.com/livekit/agents) + [livekit/sip](https://github.com/livekit/sip) | 15,602 + 516 / 2026-12-15 / Apache-2.0 | Voice agents + self-hostable SIP-to-WebRTC bridge | SIP repo: “connecting LiveKit sessions with Telephony networks with SIP Trunking.” Needs a configured trunk (Twilio/Telnyx/Plivo/Vonage or LiveKit Phone Numbers), outbound number, provider auth. Self-hosting removes LiveKit Cloud, not the carrier. |
| [dograh-hq/dograh](https://github.com/dograh-hq/dograh) | 6,415 / 2026-12-15 / BSD-2-Clause | Self-hosted Vapi/Retell alternative, visual workflows | Browser testing needs no keys, but: “Connect your own keys for LLM, TTS, STT, or Telephony (e.g. Twilio, Vonage, Telnyx).” Also Plivo/Asterisk — Asterisk still needs a trunk/line. |
| [bolna-ai/bolna](https://github.com/bolna-ai/bolna) | 856 / 2026-12-15 / MIT | Voice-agent orchestration | README: “for initiating the calls one will need to set up a Twilio account,” or Plivo. Needs account SID/token/phone number. Phone path is a Twilio/Plivo layer, not a carrier. |
| [vocodedev/vocode-core](https://github.com/vocodedev/vocode-core) | 3,814 / 2024-11-15 / MIT | Older modular voice library | Telephony app builds Twilio config from `TWILIO_ACCOUNT_SID` / `TWILIO_AUTH_TOKEN`. **Flag: Twilio wrapper for phone, stale since Nov 2024.** |
| [PatterAI/Patter](https://github.com/PatterAI/Patter) | 1,099 / 2026-11-04 / MIT | Vapi/Retell-alternative SDK | Telephony layer is “Twilio · Telnyx · Plivo”; “Provider and carrier credentials are read from environment variables.” Needs carrier number + credentials. |
| [GetStream/Agents](https://github.com/GetStream/Agents) | 8,244 / 2026-12-15 / Apache-2.0 | Go agent backend, self-hosted or hosted | Twilio/Telnyx vendors or own SIP trunk in code; README lists telephony as forwarded cost. Free tier is not account-free real-number calling. |
| [rasonyang/ai-native-callcenter](https://github.com/rasonyang/ai-native-callcenter) | 977 / 2026-12-15 / Apache-2.0 | Self-hosted FreeSWITCH AI call center | Runs “with your SIP trunk”; design doc: “PSTN / SIP trunk (via an SBC, production only).” Outbound calls from a DID you supply. |
| [rapidaai/voice-ai](https://github.com/rapidaai/voice-ai) | 769 / 2026-12-13 / GPL-2.0 + additional terms | Voice-AI orchestration | “Add your API keys (OpenAI, Anthropic, Deepgram, Twilio, etc.)” SIP/Asterisk channels still need an external trunk/line. |
| [C4rohan/Lampline](https://github.com/C4rohan/Lampline) | 124 / 2026-12-14 / Apache-2.0 | Local phone-agent builder, local AI option | Twilio, Telnyx, or any SIP trunk/PBX. Its Google Voice test note says: “You press Call yourself: Google Voice doesn't allow automated dialing.” Not an automation route. |
| [mutonby/agentring](https://github.com/mutonby/agentring) | 597 / 2026-12-10 / Apache-2.0 | AI rings your paired phone app | **App only.** “no phone numbers, no Twilio… calls go over VoIP straight to the app.” Proves the distinction: no carrier = only its own app. |
| [mohitbadwal/ringback](https://github.com/mohitbadwal/ringback) | 35 / 2026-06-23 / Apache-2.0 | “No paid telephony” AI calls via Linphone | **SIP app only.** Requires “A free Linphone SIP account” and the Linphone app on the receiving phone. Rings the app, not a carrier number. |

## Telephony engines and softphones

| Repo | Stars / last push / license | What it does | What it needs for ordinary numbers |
|---|---:|---|---|
| [asterisk/asterisk](https://github.com/asterisk/asterisk) | 3,761 / 2026-12-10 / GPLv2 | Open-source PBX/telephony toolkit | SIP trunking provider, or telephony hardware on a real line. Sample config: “This is a simple registration that works with some SIP trunking providers.” |
| [signalwire/freeswitch](https://github.com/signalwire/freeswitch) | 5,371 / 2026-12-15 / MPL-1.1 | Software telecom switch/PBX | SIP provider/gateway with termination. README: “Combined with our hosted cloud platform, SignalWire, FreeSWITCH can interconnect with the outside world.” |
| [jambonz/jambonz-feature-server](https://github.com/jambonz/jambonz-feature-server) | 104 / 2026-12-08 / MIT | Programmable voice platform | Configured VoIP carrier + SIP gateway. Its outbound code logs “no outbound carriers found” and ends the call if none exists. |
| [kamailio/kamailio](https://github.com/kamailio/kamailio) | 3,027 / 2026-12-15 / GPLv2 (some BSD) | SIP proxy/registrar | A PSTN gateway address you supply. Config returns: “PSTN routing enabled but pstn.gw_ip not defined.” |
| [OpenSIPS/opensips](https://github.com/OpenSIPS/opensips) | 1,560 / 2026-12-11 / GPLv2 | SIP routing server | PSTN carriers/gateways. Sample: “to route calls to and from PSTN Carriers (GW).” |
| [BelledonneCommunications/linphone-desktop](https://github.com/BelledonneCommunications/linphone-desktop) | 526 / 2026-12-10 / GPL-3.0 | SIP softphone | Internet/SIP by itself. Real numbers only if the SIP service/PBX it logs into provides termination. |
| [savoirfairelinux/jami-daemon](https://github.com/savoirfairelinux/jami-daemon) | 171 / 2026-12-15 / GPL-3.0-or-later | Peer-to-peer calls + SIP client | Jami peers free; ordinary numbers need an external SIP PBX/service with a trunk/line. |
| [baresip/baresip](https://github.com/baresip/baresip) | 2,299 / 2026-12-15 / BSD-3-Clause | Modular SIP softphone | SIP accounts/peer-to-peer only; no termination included. |

Note: a commercial SIP account is not literally the only architecture — a self-owned gateway or telephony hardware on a physical line also works. That still needs a line and hardware, so it is not software-only free calling. Some trunks use IP authentication instead of passwords; the essential thing is the authorized connection, not an API key.

## SIM-to-SIP gateways — real numbers, through a SIM you already have

| Repo | Stars / last push / license | What it does | Requirements per its own docs |
|---|---:|---|---|
| [pulpoff/gsm2sip](https://github.com/pulpoff/gsm2sip) | 206 / 2026-12-14 / MIT | Android cellular ↔ SIP bridge, calls + SMS | “A dedicated rooted Android phone with a local SIM card” — Magisk root, SIM with voice plan, supported chipset/firmware, SIP server. |
| [sparkcyf/android-voice-sip-agent](https://github.com/sparkcyf/android-voice-sip-agent) | 69 / 2026-12-08 / GPL-2.0 | Android phone as single-line cellular SIP trunk | Shizuku (restart after reboot), no root, PBX credentials, cellular SIM/service, hidden Android audio APIs. “the phone places it on the cellular network.” One call at a time. |
| [ttabouch12/simbridge](https://github.com/ttabouch12/simbridge) | 35 / 2026-12-15 / GPL-2.0 | SIM phone relays calls/SMS to other devices | “Android 13 or newer, with a SIM, no root needed” + Shizuku; same WiFi/hotspot or VPN. |
| [k-chatz/bluetooth-gsm-sip-gateway](https://github.com/k-chatz/bluetooth-gsm-sip-gateway) | 28 / 2026-05-25 / no license listed | Asterisk chan_mobile in Docker, Bluetooth hands-free | Paired mobile phone with Bluetooth HFP; “Place outgoing calls from your SIP client via your mobile phone.” Calls go through that phone's line. |
| [bg111/asterisk-chan-dongle](https://github.com/bg111/asterisk-chan-dongle) | 386 / 2023-12-26 / Other | Huawei USB dongle channel driver | Compatible dongle + SIM. “Disable PIN code on your SIM card.” Alpha, old hardware list. |
| [AuroraRAS/gsm2sip](https://github.com/AuroraRAS/gsm2sip) | 5 / 2026-12-09 / GPL-3.0 | Linux cellular modem ↔ SIP | Real modem + line; dummy mode only simulates. “bridges cellular modems and SIP.” |
| [gregvish/gsm-sip-gw](https://github.com/gregvish/gsm-sip-gw) | 16 / 2023-08-19 / AGPL-3.0 | Quectel LTE modem forwards calls/SMS to SIP | Specific modem, antenna, custom firmware. Inbound documented; outbound ordinary calling not documented in README examined. |

## Flagged — not recommended

- **Twilio wrappers presented as callers:** Vocode phone path, Bolna/Patter phone layers — useful code, but the account and number are Twilio's/Plivo's/Telnyx's.
- **TextNow automation:** e.g. PyTextNow_API (85 stars, unmaintained since 2023, SMS/MMS wrapper needing an authenticated TextNow account). Account-creation/anti-bot repos excluded.
- **Google Voice automation:** keep-alive SMS projects, not a voice gateway. Google prohibits automated calling.
- **Caller-ID spoofing / “no KYC” trunk toolkits:** presuppose a trunk or present fraud risk. Not legitimate free termination; no links or instructions here.
- **Toll fraud / open PBX use:** unauthorized use of someone else's paid service, not open-source free calling.
- **Dead claims:** GitHub search `PSTN termination` returned 0 repos; `free PSTN calls` returned one 0-star repo last pushed in 2018.

## What this means for our caller

Our program already is the same kind of software as the serious repos above: profiles, dynamic conversation, SIP, recording. Swapping in Pipecat, Dograh, Asterisk, or jambonz would not remove the missing piece — their own docs require the same carrier account/trunk, or a SIM gateway.

Real choices remain:

1. **Cheap provider account** — see `WIFI-ACCOUNT-OPTIONS.md` (SignalWire about $7 to start).
2. **A real SIM phone offered as the line** — gsm2sip / android-voice-sip-agent / SimBridge / Bluetooth chan_mobile, unproven on the exact phone, carrier terms and owner consent required.
3. **App-to-app free** — rings our own app/SIP account only, never an ordinary number.
