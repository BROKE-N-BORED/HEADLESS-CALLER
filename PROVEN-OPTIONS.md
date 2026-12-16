# Proven permanently free calling options

Checked 2026-12-15 from official/project sources first. No signup, account, call, download, or installation was made for this research.

Scope is only ongoing $0 software/services and whether they can lawfully plug into our headless caller to reach real US phone numbers. “Proven” below means the maker/project documents it working; it does not mean tested on Joshua's exact phone or PC. Consumer services can change terms or reclaim inactive numbers, so ongoing $0 is not a lifetime guarantee unless the source says so.

## Plain verdict

No standalone, permanently $0 service was found that lawfully gives our headless AI caller its own real US number and outbound access to ordinary phone numbers.

The real $0-software exception is a phone line the owner already offers: an Android SIM-to-SIP gateway, or possibly a Bluetooth hands-free gateway, can carry that existing SIM call to the PC. That does not create a free phone line; the SIM, carrier terms, device support, and owner consent still control it. None of the Android gateway routes is proven on Joshua's exact phone yet.

## 1. Free consumer WiFi calling

### TextNow — real numbers, no lawful headless plug-in

- **Proven/advertised:** TextNow says calling and texting US and Canada numbers is free over the device's internet connection; the free number can be recycled after inactivity.
- **Boundary:** Its FCC robocall mitigation plan says the terms prohibit autodialing, robodialing, robocalling, any other automated calling or messaging, and third-party software or systems used to automate calling or messaging.
- **Result:** Human app use only for this project. No official SIP/API automation path was found.

Sources: https://supportfree.textnow.com/hc/en-us/articles/115000370623-WiFi-Talk-Text-and-Ad-Free-FAQ ; https://fccprod.servicenowservices.com/api/x_g_fmc_rmd/rmd/attachment?sys=8b6a05051b7434102eb2a82fe54bcb16

### Google Voice — real numbers, automation prohibited

- **Proven/advertised:** Google says almost all calls from the US to US and Canada numbers are free, with a few specific numbers excepted.
- **Boundary:** Google's Acceptable Use Policy says not to automate its system to make calls or send messages automatically, and not to reverse engineer the service.
- **Result:** No lawful headless plug-in found.

Sources: https://support.google.com/voice/answer/3379129?co=GENIE.Platform%3DAndroid& ; https://support.google.com/voice/answer/9230450?hl=en-GB

### Talkatone — real numbers, personal app use

- **Advertised:** Talkatone says it provides a US number and free calls/texts to most US and Canadian numbers.
- **Boundary:** Its terms limit use to the person's own internal, personal, non-commercial use, not on behalf of or for the benefit of a third party. No official SIP/API automation path was found.
- **Result:** Not a proven lawful headless plug-in.

Sources: https://www.talkatone.com/get-free-internet-calls-to-cell-phones/ ; https://www.talkatone.com/terms-of-use-v2/

### TextFree — real numbers, human operators only

- **Advertised:** Pinger describes TextFree as free texting and calling through free phone numbers, with no phone plan required.
- **Boundary:** Pinger's master terms say its apps and services are for human operators for normal user activity and may not be used as part of automated operations or systems.
- **Result:** No lawful headless plug-in.

Sources: https://i.pinger.com/ ; https://www.sideline.com/terms-of-service/

## 2. Open-source calling software and free SIP networks

These are real, useful, and $0 software. By themselves they do not supply a US phone number or ordinary-number termination.

- **Linphone:** Open-source SIP softphone with a free community SIP service. Linphone states mobile/landline numbers cannot be reached without a third-party SIP trunking service, and free `sip.linphone.org` accounts cannot be associated with a virtual number. https://www.linphone.org/en/getting-started/ ; https://www.linphone.org/en/faq/
- **Jami:** Free/libre peer-to-peer calling and a SIP client. Its docs say reaching a landline/mobile through SIP requires an account from a SIP provider. https://docs.jami.net/user/sip-account.html ; https://docs.jami.net/_sources/user/introduction.md.txt
- **Asterisk:** Proven open-source PBX/telephony engine. Its SIP examples connect Asterisk to a service provider trunk; Asterisk itself is the switch, not the outside line. It also has the Bluetooth mobile channel discussed below. https://docs.asterisk.org/Configuration/Channel-Drivers/SIP/Configuring-res_pjsip/res_pjsip-Configuration-Examples/
- **jambonz:** Open-source voice-AI telephony platform, explicitly “bring your own” carriers/SIP trunks, speech/AI, and infrastructure. https://docs.jambonz.org/guides/get-started/jambonz-overview
- **Pipecat:** Open-source voice-agent framework. Its telephony docs start with a carrier or SIP provider calling a webhook and streaming media. https://docs.pipecat.ai/pipecat/deployment/telephony-in-production
- **LiveKit SIP:** SIP layer for agents/rooms. Its setup requires a third-party SIP trunk and a number associated with that trunk. https://docs.livekit.io/telephony/start/sip-trunk-setup/
- **iptel.org:** Free SIP accounts, described by the project as free for lifetime but provided as-is. It explicitly does not offer PSTN termination. https://www.iptel.org/

No current permanently free inbound-only US DID suitable for this tool was proven in the official sources checked. Free SIP addresses above are not US phone numbers.

## 3. Remote Android phone / real SIM bridge

This route uses a real SIM and phone the owner offers. The software can be $0; the existing line is not created by the software.

### Termux dialing — dial control only, not call audio

Termux:API is the official Termux add-on exposing Android device functions to command-line programs, and it includes telephony calling. That can start a normal phone call from a script with the owner's permission, but Termux dialing by itself does not give our PC the two-way call audio, answer detection suitable for a voice agent, or a SIP stream. It is a dialer trigger, not a complete bridge.

Source: https://github.com/termux/termux-api

### Android call-audio limit for ordinary apps

Android's `VOICE_CALL`, `VOICE_UPLINK`, and `VOICE_DOWNLINK` capture sources require `CAPTURE_AUDIO_OUTPUT`. Android documentation says that permission is reserved for system components and is not available to third-party applications. During a voice call, an ordinary app therefore cannot simply tap both sides digitally.

Sources: http://developer.android.com/reference/android/media/MediaRecorder.AudioSource.html ; https://developer.android.com/media/platform/sharing-audio-input

That is why current Android gateway projects use root/privileged placement, Shizuku shell privileges, hidden platform behaviour, Bluetooth hands-free audio, or room audio. Those are materially different trust and reliability choices.

### Samsung Text Call — proven human text-to-voice, not headless

Samsung's US support page says Text Call works for incoming and outgoing calls on supported Galaxy phones: the other person's speech is transcribed on screen, the owner types or picks a quick response, and Bixby reads it aloud. Transcripts are stored in the Phone app. Menu availability varies by model/OS, and Samsung notes Wi-Fi calling had to be disabled on One UI 5 devices.

No official API for our headless caller to receive the live transcript or send replies was found. It is a human-operated phone feature, not a lawful plug-in established for this tool.

Source: https://www.samsung.com/us/support/answer/ANS10003690/

### Built-in Android call recording — device/region dependent

- **Samsung:** Samsung's US support page says call recording is available in the Samsung Phone dialer on Galaxy phones updated to One UI 7.0 or higher; transcripts/summaries are unavailable on some listed A-series models. https://www.samsung.com/us/support/answer/ANS10004613/
- **Google Phone app:** Google says only certain devices and operators support recording, the country/region must support it, non-Pixel devices need Android 9+, and Pixel devices need Pixel 6+ with Android 14+. Recordings are stored on-device. https://support.google.com/phoneapp/answer/9803950?hl=en-GB

Built-in recording can preserve a human-handled SIM call where the exact phone has it. It does not by itself stream live audio to our caller or prove remote start/stop/export for every device.

### Speakerphone / room-audio bridge — possible, unproven here

A phone on speaker beside a PC microphone and speaker avoids Android's digital call-audio restriction, but it is an acoustic loop: echo, feedback, room noise, automatic gain, and the phone's echo canceller can cut off either side. No proven open-source package was found that makes this reliable for our headless caller. Treat it as an unproven bench experiment, not a production route.

### Bluetooth hands-free gateway — standard profile, modern phone unproven

Asterisk `chan_mobile` was built to use Bluetooth cell/mobile phones as phone-line devices and headsets as extensions, using BlueZ on Linux. Asterisk docs require a working Bluetooth adapter/subsystem and say one device can connect to an adapter at a time. Android supports the Bluetooth Headset/Handsfree profiles and SCO call audio.

This is the cleanest standards-based idea when the PC is within Bluetooth range of the offered phone: the PC acts like a hands-free unit, so call audio can reach Asterisk and then our program. It is not a remote-over-internet Termux bridge by itself, and current compatibility with Joshua's exact Android phone, Bluetooth adapter, codecs, DTMF, and call control is unproven.

Sources: https://docs.asterisk.org/Configuration/Channel-Drivers/Mobile-Channel/Mobile-Channel-Requirements/ ; https://docs.asterisk.org/Configuration/Channel-Drivers/Mobile-Channel/Mobile-Channel-Concepts/ ; https://developer.android.com/reference/android/bluetooth/BluetoothHeadset.html

FreeSWITCH's old `mod_gsmopen` route is for compatible USB GSM modems/dongles, not a modern Android phone bridge, and was not counted as proven for a current US Android SIM setup. https://lists.freeswitch.org/mailman3/hyperkitty/list/freeswitch-users@lists.freeswitch.org/thread/4A5KUINIJXPE77CQ62XLBSJ3DZ44LX2Z/?sort=date

### Open-source Android GSM/SIM gateway projects

#### gsm2sip — project-verified on specific rooted phones

MIT-licensed Android GSM-SIP gateway. The project says a dedicated rooted phone with a local SIM bridges inbound and outbound cellular calls to a SIP server, with digital audio on supported phones and a Magisk module making the app privileged. It lists live-call verification on specific devices/firmware, including Poco X3 NFC, Galaxy S4 Mini, Pixel 7, Galaxy S10e, OnePlus 9R/6T, and a specific Galaxy A10 firmware; other devices are contributed or unverified.

**Status:** Real and project-verified for named hardware, not independently tested here and not generic Android support. Root/privileged audio access requires a security audit and a dedicated phone decision.

Source: https://github.com/pulpoff/gsm2sip

#### android-voice-sip-agent — unrooted, hidden-API hobby project

GPL-2.0 project that registers an Android 11+ phone to a PBX as a single-line cellular/SIP trunk. It uses Shizuku shell privileges and hidden platform APIs, says inbound/outbound calls and two-way audio were verified, and lists tested/community-reported devices. It also warns plainly that it is a hobby project built on undocumented Android behaviour, may stop working after an OS update, may drop or misroute calls, supports one call at a time, lacks early media, and other vendors may not work.

**Status:** Promising and current, but not production-proven or proven on Joshua's phone. Shizuku must be restarted after reboot according to the project.

Source: https://github.com/sparkcyf/android-voice-sip-agent

#### SimBridge — recent no-root SIM gateway

GPL-2.0 project that turns a SIM phone into a WiFi gateway for another Android phone and says computers/iPhones can also use the SIM through SIP apps. It uses Shizuku for the call-audio tap, TLS/SRTP between phones, and lists call recording on the main phone. The repository is very recent and feature-heavy.

**Status:** Advertised/project-documented, not independently proven here. Its exact SIP compatibility with our caller, device support, security, and carrier behaviour would need an audit and a controlled test on the offered phone.

Source: https://github.com/ttabouch12/simbridge

## 4. Server-side recording on the PC

Proven in our tool when SIP/RTP audio actually reaches the PC.

Our caller already saves WAV audio, transcript, structured answers, and history on the PC. Verified 2026-12-15: a local mock SIP provider call produced a 26.8-second WAV with two-way RTP/PCMU, DTMF, and STT; the internal synthetic call produced a 38.11-second WAV. The sandbox proved SIP/TCP plus RTP/TCP on localhost; UDP, NAT traversal, TLS/SIPS, a real gateway, and a real phone call remain unproven.

So the recording answer depends on the bridge:

- **Android SIP gateway or Bluetooth-to-Asterisk:** PC-side WAV is the right design, once audio reaches our SIP tool.
- **Termux dialing alone:** no PC call audio, so no PC recording.
- **Samsung Text Call:** phone transcript, not our PC WAV.
- **Built-in phone recording:** phone-side file where supported, separate from our server recording.
- **Speakerphone:** PC can record the room, with the quality/echo caveats above.

Local evidence: `README.md`, `output/mock-sip-provider.wav`, `output/synthetic-auto-shop.wav` in this directory.

## Lawful-use boundary

Any real call route still needs the SIM/phone owner's clear consent, the carrier's terms checked for gateway/AI use, a real assigned caller ID, clear AI and recording/transcription disclosure, consent where the applicable state law requires it, reasonable hours and rate limits, opt-out respect, and no emergency, bulk, spoofed, impersonation, or locked-app automation use. A gateway project existing does not prove a particular carrier plan allows that use.

## Single best $0-software path

There is no proven standalone $0 path to real numbers. If the owner offers a real SIM phone, the most direct current candidate is a supported Android SIM-to-SIP gateway feeding our existing SIP caller, because then profiles, dialog, transcript, and PC-side WAV stay in our program. It is not proven until the exact phone, Android version, carrier terms, security model, SIP transport/codec, two-way audio, DTMF, disconnect behaviour, and recording disclosure pass a controlled test. Bluetooth `chan_mobile` is the standards-based alternative when the phone can stay beside the PC, also unproven on the exact modern phone.
