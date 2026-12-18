# HEADLESS-CALLER — lawful phone-number routes

Checked: **2026-12-16**. Research only: no account was created, no call was placed, and no money was spent. Trials, consumer-app automation, spoofing, and fraud are excluded.

## Bottom line

1. **No current, permanently free, SIP-delivered US PSTN number was found.** Callcentric and IPComms officially discontinued their free-number programs; didlogic does not offer US numbers; free SIP networks do not provide PSTN numbers.
2. **No verified free route to ordinary US landlines/mobiles was found.** Toll-free calls are the narrow exception inside some paid carrier accounts because the toll-free arrangement pays for the call. Old unauthenticated toll-free gateways are stale/unproven and should not be used without current operator terms and permission.
3. **Cheapest published paid candidate:** Callcentric North America Basic plus a suitable DID, **only if Callcentric confirms in writing that this disclosed, consented, one-at-a-time AI use and the selected DID are allowed**. The $1 Dollar Unlimited DID is marked residential only, so it must not be assumed suitable. If Callcentric will not confirm, SignalWire is the clearer developer/SIP fallback, with Telnyx having the clearest AI policy found in the prior report.
4. WebRTC, ENUM, XMPP, open-source phone stacks, conference bridges, and ham radio do not remove the need for a paid carrier or an already-active SIM for ordinary PSTN calls.

## Verdict table

| Route | Alive/current? | Real US PSTN? | Direction | SIP credentials? | Automation/AI | Cost / gate | Verdict |
|---|---|---|---|---|---|---|---|
| Callcentric free number | Discontinued, verified | Was yes | Inbound | Was SIP | N/A | Replaced by $1/mo DID | Dead |
| IPComms free DID | Ended Sep 2026, verified | Was yes | Inbound/2WAY | Paid service yes | Not established | Paid DID $1.50/mo + $1 setup | Dead as free route |
| didlogic | Alive | No US numbers | Non-US | Yes | Not relevant | $20/mo core minimum | No |
| IPKall / US Sipgate equivalents | No current official offer found | Unproven | Unproven | Unproven | Unproven | Unproven | Do not use |
| TollFreeGateway | Old listings only | Toll-free only, unproven | Outbound TF | Old unauthenticated SIP claim | No current terms | Unknown | Stale/unproven |
| Alcazar free TF | Company alive; free offer unproven | TF only if still offered | Outbound TF | Old listing | No current terms | Unknown | Unproven |
| SIP Broker | Wiki alive | No own DID/general termination | Peering | SIP peering | Not proven | Free peering | Not PSTN line |
| Flowroute | Alive | Yes | Both | Yes | Not established here | Paid; DID $1 | Paid carrier |
| Telnyx/BulkVS toll-free | Alive | TF | Outbound TF | Account SIP | Account rules apply | Funded/verified account | Not standalone free |
| iptel | Alive | No | SIP-to-SIP | Yes | Service as-is | Free | Test endpoint only |
| Linphone free | Alive | No | SIP-to-SIP | Yes | Community service | Free | Test endpoint only |
| iNum/eNum +883 | Transitioned/decommissioned 2020 | No US DID | N/A | N/A | N/A | N/A | Dead |
| OnSIP free | Alive | No; free cannot dial numbers | SIP/web | Yes | Paid PSTN separate | Free SIP; DIDs paid plans only | Not PSTN |
| Callcentric paid | Alive | Yes | Both | Yes, registration | Business plans exist; AI not expressly approved | Card/debit, 911 address; see below | Cheapest candidate, gated |
| SignalWire | Alive | Yes | Both | Yes | Developer carrier; exact setup terms to confirm | $5 minimum funding, practical ~$7; auto top-up | Clear fallback |
| BulkVS | Alive | Yes | Both | Yes | Official AI/KYC/minimum incomplete | DID $0.06/mo, inbound $0.0003/min | Cheapest DID, incomplete |
| Anveo Direct | Alive | Yes | Both | No registration; IP auth | Not established | $25 minimum top-up | Poor home-NAT fit |
| Telnyx | Alive | Yes | Both | Yes | Clearest disclosed-AI policy in prior report | $10 minimum payment reported; verification | Safer policy, more gate |
| VoIP.ms | Alive | Yes | Both | Yes | Automated-dialer pre-authorization issue | $15 minimum deposit | Gated |
| Twilio | Alive | Yes | Both | SIP interface | Developer carrier | DID $1.15/mo; higher minutes | Works, not cheapest |
| Plivo | Alive | Yes | Both | No REGISTER reported | Developer carrier | $25 recharge + 3% card fee reported | Higher start |
| DIDWW | Alive | Yes | Both | Yes | Not established here | $30 minimum balance | Higher start |
| Zadarma | Alive | Yes | Both | Yes | Illegal robocalling/auto-dialling barred; external AI not expressly approved | $5 minimum top-up reported official; US number $2/mo | Candidate, clarify first |
| Own SIM/eSIM gateway | Projects exist | Yes, if line active | Both in principle | Local gateway | Carrier terms unproven | Example active line $5/mo before taxes/fees | No active line = no route |
| Bluetooth hands-free | Software exists | Through active phone line | Both in principle | Local Asterisk | Carrier terms unproven | Needs active line/hardware compatibility | Unproven on exact setup |
| WebRTC | Alive | Only via carrier | Both via carrier | WebRTC/SIP | Carrier rules | Transport + PSTN + DID charges | Does not make PSTN free |
| Open-source TextNow-style stacks | Alive | Only via carrier/SIM | Depends | Depends | Carrier rules | Twilio/Vonage/Telnyx/SIM required | Removes lock-in, not cost |
| ENUM | Technical system | Does not create number | Routing only | If owner publishes it | N/A | No consumer US DID offer found | No |
| JMP.chat/Cheogram | Alive | Yes | Both | Yes | Automation banned | $4.99/mo | Not allowed for this app |
| Snikket | Alive | No by itself | XMPP | No PSTN SIP | N/A | XMPP only | No |
| Hushed | Alive | Yes, app number | Both in app | No official SIP/API found | No headless route found | US unlimited $6.99/mo | No |
| Free conference bridges | Alive | Shared dial-in, not own DID | Conference | No SIP credentials found | Headless use not established | Carrier charges may apply | No |
| Ham/AllStarLink | Alive | Radio; autopatch needs trunk | Radio/node | Node VoIP | Licensed amateur rules | Licence required | No |

## 1. Free inbound US DIDs

### Callcentric — verified discontinued

Callcentric's official FAQ labels the Free Phone Number plan discontinued. It formerly cost $0/month, had three inbound channels, covered only a few New York rate centers, was limited to two per account, and required a minimum one-minute received call every 90 days. Callcentric attributes the end to abuse costs and sharply reduced wholesale carrier-access revenue.

Replacement: **Dollar Unlimited**, $1.00/month, $0 setup on the product page, two inbound channels, unlimited inbound, no minimum-call/90-day rule, $5 port-out/unlock fee, in major New York rate centers and parts of New Jersey, Massachusetts, and Illinois. Important restriction: the product page says **“RESIDENTIAL ONLY.”** US/Canada paid service also triggers 911 address requirements; see paid section.

Sources, checked 2026-12-16:
- https://www.callcentric.com/faq/46
- https://www.callcentric.com/dids/dollar_unlimited_phone_number
- https://www.callcentric.com/dids/free_phone_number

### IPComms — verified ended

IPComms says the complimentary/free DID program is over and 2WAY free DID service was discontinued. A transition trial for former holders is not a permanent answer. Current paid US local DID was listed at $1.50/month plus $1 setup, toll-free $2/month plus $1 setup, inbound $0.009/minute and outbound $0.010/minute. SIP is supported; exact new-account host/credentials come from the portal. Phone/identity verification and a card may be required. Minimum prepaid amount, AI permission, inactivity, and E911 details were not fully established from public pages.

Sources, checked 2026-12-16:
- https://www.ipcomms.net/blog/free-did-numbers/
- https://2way.ipcomms.net/
- https://www.ipcomms.net/phone-numbers/local/
- https://www.ipcomms.net/resources/faq/

### didlogic and older equivalents

didlogic explicitly does not currently offer US numbers or US 911. Its core account minimum monthly commitment is $20; a promotional trial was excluded.

Sources, checked 2026-12-16:
- https://didlogic.com/account-levels/
- https://didlogic.com/compare/twilio/
- https://didlogic.com/compare/

No current official IPKall or US Sipgate free-DID offer was found. That is **no verified current route**, not proof about every historical account.

## 2. Free toll-free SIP termination

Toll-free is economically different: the called toll-free subscriber/carrier arrangement normally pays, so a carrier can offer free or credited outbound toll-free while still charging for ordinary numbers.

- **TollFreeGateway:** only old mailing-list/tutorial evidence was retrieved, mainly 2008-2012. No current official offer, caller-ID policy, automation permission, or operating status was verified. Do not test it by placing a call. Example: https://lists.freeswitch.org/mailman3/hyperkitty/list/freeswitch-users@lists.freeswitch.org/message/YXXDX4OMUO42RD73ACB3HG5M3NTG2N3D/
- **Alcazar:** a VoIP-Info listing updated 2022-02-16 described registration-less toll-free termination, but no current official free offer or automation terms were retrieved. Its official toll-free origination page is a paid wholesale product, not proof of free termination.
  - https://www.voip-info.org/alcazar-networks-inc/
  - https://www.alcazarnetworks.com/
  - https://www.alcazarnetworks.com/origination_tf.php
- **SIP Broker:** free peering/aliases and some PSTN access numbers, but no own US DID and no general ordinary-number termination. If no ENUM/SIP route exists, the user's own provider is still needed.
  - https://faq.sipbroker.com/tiki-index.php
  - https://faq.sipbroker.com/SIP+Broker+alias
- **Flowroute:** current official pricing is paid: domestic inbound from $0.005/minute, US lower-48/Canada outbound from $0.00833/minute, toll-free inbound from $0.00975/minute plus $0.00530 dip charge/call, DID $1.00. Exact minimum and AI terms were not established. https://flowroute.com/pricing-details/
- **Telnyx:** outbound toll-free is free inside its account. https://telnyx.com/pricing/elastic-sip
- **BulkVS:** outbound toll-free earns account credit from $0.0012/minute for 1-99,999 minutes, capped by account usage rules. Account required. https://www.bulkvs.com/pricing.html and https://www.bulkvs.com/faqs/8yy-pay.php

All checked 2026-12-16.

## 3. Free SIP networks and peering

- **iptel.org:** alive, free SIP account, registrar/proxy `sip.iptel.org`, port 5060. It explicitly does not offer PSTN termination; a third-party SIP account is needed. As-is/as-available. https://www.iptel.org/
- **Linphone:** free `sip.linphone.org` community account. Official pages say mobile/landline numbers require a third-party SIP trunk and free accounts cannot be associated with a virtual number.
  - https://www.linphone.org/en/getting-started/
  - https://www.linphone.org/en/faq/
- **SIP Broker:** peering only, above.
- **iNum:** Bandwidth/Voxbone +883 5100 support was transitioned to ITU in Q2 2020 because the initiative had become largely redundant. Not a current US number route. https://www.bandwidth.com/blog/what-is-inum-and-wheres-it-going/
- **OnSIP:** official Get OnSIP page says free SIP users “will not be able to dial phone numbers”; support says DIDs are only for billable plans.
  - https://www.onsip.com/getonsip
  - https://support.onsip.com/hc/en-us/articles/9676771478797-Phone-Numbers

These are useful for SIP-to-SIP testing, not a phone line. Checked 2026-12-16.

## 4. Wholesale and cheap carrier APIs/SIP

### Callcentric paid — cheapest published candidate, with a real gate

Verified official list prices:

- Dollar Unlimited DID: $1.00/month, $0 setup, two inbound channels, limited NY/NJ/MA/IL geography, **residential only**, no inactivity call requirement.
- North America Basic: $1.95/month, $1.50 setup, 120 outbound minutes to US/Canada/Puerto Rico, unlimited toll-free and in-network calling, 911 monthly fee included. After included minutes, US/Canada was listed at $0.0198/minute.
- Pay Per Call: $0 monthly plan fee, but US/Canada 911 is billed separately at $1.50/month plus $1.50 setup, and a prepaid balance is needed for calls.
- Full-month list arithmetic for Dollar + North America Basic + Basic setup is **$4.45** ($1.00 + $1.95 + $1.50), before any applicable tax. This is **not a guaranteed first checkout**: Callcentric bills in advance; before the 20th it charges the remainder of the current month, after the 20th the remainder plus the following month, and Dollar Unlimited is not prorated. The checkout screen must be checked before paying. Official FAQ says New York sales tax applies to New York addresses; do not assume taxes/fees beyond what checkout shows.
- Payment: credit/debit card, PayPal, or wire with processing fee. Terms require a valid email and accepted credit/debit card when service is activated, and allow credit/fraud checks.
- 911: physical street address where service will be used is required for US/Canada paid rate plan/number. The app blocking emergency numbers does not remove the provider's provisioning requirement.
- Inactivity: Dollar has no minimum-call rule; positive balances are not expired according to the billing FAQ. Monthly services still must be paid.

Automation/AI: terms prohibit auto-dialing and telemarketing on residential flat-rate plans. They say business use may only be through Pay-Per-Call, North America Basic, 500, or 1000, and prohibit unlawful/deceptive/fraudulent use, false caller identity, cherry-picked/LCR/wholesale traffic. **No express approval of disclosed AI calling was found, and Dollar is residential only.** Therefore Callcentric is not “approved” merely because SIP and business outbound plans exist. Get written confirmation for the exact use and DID product before spending.

SIP details verified from official guides:

- Registrar/domain/realm/outbound proxy: `sip.callcentric.net`
- Port: 5060
- Username and auth username: assigned `1777...` account number, or that number plus three-digit extension
- Password: extension SIP password created in the account, entered locally in the app
- Dial format: `1` plus US area code and number
- Codec/NAT: PCMU is the app's codec; real registration, UDP/TCP behaviour, NAT, and two-way audio remain unproven until tested with an authorized account

Sources, checked 2026-12-16:
- https://www.callcentric.com/compare_rate_plans/
- https://www.callcentric.com/rate/plans/north_america_basic
- https://www.callcentric.com/faq/3
- https://www.callcentric.com/faq/23
- https://www.callcentric.com/terms/
- https://www.callcentric.com/support/device/zoiper

### SignalWire — clearer developer fallback

Current official pricing retrieved: US local DID $0.50/month, toll-free DID $0.80/month, PSTN local inbound $0.0066/minute, PSTN local outbound $0.0080/minute, SIP/WebRTC $0.0030/minute, toll-free inbound $0.0147/minute, toll-free outbound $0.0069/minute, E911 $0.75/month. Leaving Trial Mode requires a card and at least $5 funding. Auto Top-Up is required for active resources, with $5 minimum threshold and $10 minimum top-up, so the prior practical start of about $7 is safer than claiming exactly $5. Exact verification, taxes/fees, E911 requirement for the exact setup, and whether SIP plus PSTN legs stack were not fully resolved from public pages; budget outbound up to $0.0110/minute until confirmed.

SIP module fields: space domain in the form `your-space.sip.signalwire.com`, SIP username/password created in the account, transport/port from current docs, purchased DID selected as caller ID/“Send As,” E.164 dialing, PCMU, NAT test required.

Sources, checked 2026-12-16:
- https://signalwire.com/pricing
- https://signalwire.com/pricing/rates
- https://signalwire.com/docs/platform/trial-mode
- https://signalwire.com/docs/platform/auto-top-up
- https://signalwire.com/docs/platform/voice/sip

### BulkVS / Bulk Solutions — cheapest DID, incomplete public terms

Official pricing: inbound voice $0.0003/minute, $0.06/month per number, E911 $0.49 per number, CNAM $0.002/query, outbound toll-free credit from $0.0012/minute. A December 2026 official DID article confirms SIP origination, North American outbound, no port-in fees, and no contract.

The official pages retrieved did **not** publish current ordinary outbound rate, DID setup, minimum deposit, KYC/ID, taxes, inactivity, or AI rules. An older article hosted by BulkVS mentioned $25 PayPal funding, $0.004/minute outbound, and 25-cent DID setup in 2020-2021; that is stale and must not be presented as current. BulkVS may be cheapest after a quote, but it is not the exact cheapest first-call route on current public evidence.

Sources, checked 2026-12-16:
- https://www.bulkvs.com/pricing.html
- https://www.bulkvs.com/direct-inward-dialing-did
- https://www.bulkvs.com/incredible-pbx

### Anveo

Anveo Direct displayed US geographic DID $0.15/month and $0.25 setup; Per Minute DID included 10 channels and $0.004/minute incoming. Official FAQ: no monthly minimum, prepaid, **$25 minimum top-up**, PayPal or wire, **no SIP registration—IP authentication only**, inbound forwarded to a SIP URI. That is a poor fit for an ordinary home NAT/dynamic IP unless a public reachable SIP endpoint is arranged. Exact US outbound and AI terms were not established.

Sources, checked 2026-12-16:
- https://www.anveodirect.com/prices/did
- https://anveodirect.com/about/faq
- https://web.anveo.com/legal.asp

### Telnyx, VoIP.ms, Twilio, Plivo, DIDWW, Zadarma

- **Telnyx:** outbound local from $0.005/minute, outbound toll-free free, inbound local from $0.0032/minute, US local number $1.00/month, emergency $1.50/month/number. Prior 2026-12-15 report found $10 minimum payment, verified mobile/physical service address, and the clearest policy for disclosed conversational AI; unsolicited calls remain prohibited.
  - https://telnyx.com/pricing/elastic-sip
  - https://telnyx.com/pricing/voice-ai-agents
- **VoIP.ms:** $15 minimum deposit and US local number $1.10/month confirmed in official wiki material; prior report found E911 $1.50/month plus $1.50 setup and automated-dialer/telemarketing pre-authorization concerns. https://wiki.voip.ms/w/index.php?title=Service_Cost&diff=21054&oldid=21016
- **Twilio:** local number $1.15/month, toll-free $2.15/month, local outbound $0.0140/minute, local inbound $0.0085/minute, browser/app WebRTC leg $0.0040/minute, SIP interface leg $0.0040/minute. Exact custom starting-balance minimum was not established from retrieved support pages.
  - https://www.twilio.com/en-us/voice/pricing/us
  - https://support.twilio.com/hc/en-us/articles/55716209928475-How-do-I-upgrade-my-trial-account-to-a-paid-Twilio-account
- **Plivo:** US local number $0.50/month, local outbound from $0.0046/minute, local inbound $0.0028/minute, toll-free outbound $0.0010/minute. Prior report found $25 minimum recharge plus 3% card fee, business-domain email/phone verification, and no REGISTER. https://www.plivo.com/sip-trunking/pricing/us/
- **DIDWW:** US local DID $1.20/month plus $0.010/minute inbound, activation equal to one month, US outbound with US caller ID $0.004/minute, **$30 minimum account balance**.
  - https://www.didww.com/coverage-and-prices/did-pricing
  - https://www.didww.com/coverage-and-prices/sip-trunking-pricing/United_States
- **Zadarma:** US number pages retrieved showed $2/month, $0 connection fee, free incoming, calls to USA $0.012/minute on Standard, SIP/PBX/forwarding, taxes included in displayed rates. Official material says minimum top-up $5 and PBX remains free only with regular top-ups. SIP host is `sip.zadarma.com` (PBX extensions use `pbx.zadarma.com`); credentials come from the account. Terms say emergency calls are not included by default, numbers can be lost after seven days without sufficient funds, and users may not spread mass commercial messages or use “robocalling, auto-dialling, forbidden by acting legislation.” Zadarma sells its own AI/autodialler features, but that does not expressly approve this external headless app. Clarify in writing, including US number documents/E911 activation, before spending.
  - https://zadarma.com/en/tariffs/numbers/united-states/new-york/
  - https://zadarma.com/en/tariffs/calls/standart/
  - https://zadarma.com/en/services/pbx/
  - https://zadarma.com/en/legal/terms-of-use/
  - https://zadarma.com/en/support/instructions/linux/linphone/

All checked 2026-12-16 unless identified as the 2026-12-15 prior report.

## 5. Already-owned SIM/eSIM and Bluetooth hands-free

There is no current $0 PSTN line to bridge without an active carrier line. A gateway can only expose a line someone already pays for or otherwise lawfully has.

Cheapest legitimate active-line example verified official on 2026-12-16: **Tello $5/month for 300 minutes, unlimited texts, no data, 30-day plan, no contract**, before any taxes/fees and subject to coverage, SIM/eSIM, and phone compatibility. https://tello.com/buy/custom_plans?plan=null-300

A consumer MVNO line does not automatically authorize AI gateway use. Carrier automated/gateway terms must be checked before purchase.

Current project reality:

- `gsm2sip`: dedicated rooted Qualcomm/LineageOS/Magisk phone and voice SIM; device/vendor-image specific, not a generic phone solution. https://git.gurk.party/t/gsm2sip/raw/tag/1.0.2/README.md
- Android Voice SIP Agent: unrooted Shizuku/hidden-API approach; Android updates may break it or misroute calls. https://blog.sparktour.me/en/posts/2026/10/10/android-shizuku-cellular-sip-gateway/
- SimBridge in the prior report: recent and not independently proven.
- Asterisk `chan_mobile`: PC acts as Bluetooth hands-free unit; inbound/outbound cellular calls in principle, but adapter, HFP codec, stack, distance, and exact modern-phone compatibility are unproven.

Ordinary Android apps cannot simply tap both sides of cellular call audio; projects rely on root/privileged access, Shizuku/hidden APIs, Bluetooth, or room audio.

## 6. WebRTC

WebRTC changes the endpoint transport, not who pays for number rental or PSTN termination. Twilio proves the split: browser/app leg $0.0040/minute, US local PSTN outbound $0.0140/minute, local number $1.15/month. SignalWire likewise prices SIP/WebRTC separately from PSTN and DIDs. No free WebRTC-to-ordinary-PSTN service was found.

Sources, checked 2026-12-16:
- https://www.twilio.com/en-us/voice/pricing/us
- https://signalwire.com/pricing

## 7. Open-source TextNow-style stacks

- Soprani.ca/Cheogram can bridge XMPP to telephony, but setup requires the user's own Twilio or Vonage account/number.
  - https://hub.soprani.ca/t/twilio-setup/53
  - https://hub.soprani.ca/t/vonage-setup/78
- Textbee is an Android SMS gateway using an owned SIM or paid SMS providers, not free voice PSTN. https://github.com/textbee/textbee
- Dashboards over Twilio/Telnyx keys, where they exist, still require those carrier accounts.

Conclusion: open source can remove app lock-in; it does not create carrier minutes or a DID. Checked 2026-12-16.

## 8. Other outside-the-box routes

### ENUM and community networks

ENUM is DNS mapping for numbers already controlled by someone. It does not create a US number or force ordinary carriers to route calls to a home SIP endpoint. No current consumer route to obtain a free US PSTN number through ENUM was found. Historical technical example, checked 2026-12-16: https://www.ietf.org/archive/id/draft-pfautz-na-enum-01.txt

Community SIP/XMPP networks reach their own users or peers. Without a carrier trunk or SIM, they do not reach ordinary numbers.

### JMP.chat / Cheogram and Snikket

JMP is real US/Canadian PSTN with SIP: $4.99 USD/month, unlimited text/picture messages, calling credit equivalent to about 120 US/Canada minutes/month, additional lines $2.45/month, outbound SIP and optional inbound SIP/SIP URI. New accounts generally must receive a text from a person before sending/calling unless referred or porting in; numbers are reclaimed 30 days after cancellation unless ported.

Decisive restriction: automated/business use is not allowed—“no automations, marketing, or campaigns.” Therefore JMP is not allowed for HEADLESS-CALLER despite SIP. https://jmp.chat/faq

Snikket is XMPP messaging/calling among XMPP users and provides no PSTN number by itself. It can complement JMP, but JMP's automation ban still controls.
- https://snikket.org/faq/
- https://snikket.org/blog/snikket-2023-funding/

Checked 2026-12-16.

### Hushed

Hushed is a paid consumer second-number app. Official support listed Canada/continental US unlimited at $6.99 USD/month for one line. Terms say it cannot be used for 911/emergency calling. No official SIP credentials or headless voice API were found.

Sources, checked 2026-12-16:
- https://support.hushed.com/hc/en-us/articles/360015503052-Pricing-Packages-What-type-of-plans-are-offered-on-Hushed
- https://hushed.com/terms-of-service/

### Free conference bridges

FreeConferenceCall provides shared conference dial-in numbers and access codes, not the user's own DID. There may be no conference fee, but callers pay carrier/long-distance charges; optional One Number and toll-free features are paid. No SIP credentials or official headless/AI API were found. A program would still need a lawful PSTN or approved web route to join, and using a shared bridge as a disguised general phone line is not established as allowed.

Sources, checked 2026-12-16:
- https://www.freeconferencecall.com/free-international-conference-call/tos.htm
- https://www.freeconferencecall.com/support-center/en/us/articles/frequently-asked-questions
- https://www.freeconferencecall.com/support-center/en/za/articles/phone-number-management

### Ham / AllStarLink

AllStarLink is an amateur-radio network; account creation requires an amateur licence. Autopatch lets radio users reach PSTN through a VoIP trunk connected to the node—it does not supply a free carrier trunk or general consumer line. The telephone portal is for licensed account holders with a PIN to reach nodes.

Sources, checked 2026-12-16:
- https://allstarlink.org/
- https://allstarlink.github.io/basics/portal/
- https://allstarlink.github.io/basics/glossary/

### Google Voice alternatives with APIs

The legitimate API alternatives found are paid carriers above, JMP with automation banned, or open-source front ends over Twilio/Vonage/Telnyx. No free consumer-number service with lawful headless AI SIP/API was found. TextNow/Google Voice automation was excluded by task and by the prior reports' terms findings.

## Recommendation

### (a) Free legitimate inbound number

**None real and current was found.** Do not build a provider module around Callcentric free, IPComms free, TollFreeGateway, Alcazar free toll-free, ENUM, or a conference bridge. Free Linphone/iptel/OnSIP accounts are only SIP test endpoints.

### (b) Cheapest outbound and exact human steps

**First ask Callcentric, in writing, before any payment:**

> I want one SIP registration from my own computer, one call at a time, only to people/businesses where the call is consented or otherwise lawful, with fixed AI and recording disclosure, emergency numbers blocked, no telemarketing, no bulk dialing, no resale/LCR, and caller ID only from a DID on my account. Is this allowed on North America Basic or Pay Per Call, and which DID product may I use given Dollar Unlimited is residential only?

If Callcentric confirms a suitable DID and plan:

1. Joshua personally creates the account and completes email verification.
2. He personally enters payment details and the accurate physical 911 service address. Credentials and payment data should not be sent through chat.
3. He orders only the confirmed outbound plan and DID, checking the advance-billing checkout total before paying.
4. He creates/sets the extension SIP password, routes the DID to that extension, and selects the DID as outbound caller ID where the portal requires it.
5. He enters locally in the app: `sip.callcentric.net`, port 5060, assigned `1777...` username/auth username, SIP password, DID/caller ID, dial format `1` + area code + number, PCMU.
6. First test is one authorized, consented call, checking registration, ringing, two-way audio, disclosure, hangup, recording, and billed amount. UDP/NAT is not proven until that test.

If Callcentric does not confirm, use **SignalWire** as the clearer developer/SIP fallback: Joshua personally creates/funds the account, accepts auto top-up, buys a US local DID, creates SIP credentials, assigns the DID, and enters the space SIP domain, username, password, transport/port, DID, and E.164 format locally. Budget about $7 to start rather than exactly $5, plus any checkout taxes/fees/E911. If policy clarity matters more than the lowest start, Telnyx was the clearest disclosed-AI carrier in the prior report, with a $10 minimum payment and stronger verification.

BulkVS and Zadarma should only beat those choices after written current quotes covering minimum funding, KYC/ID, DID setup, ordinary outbound, E911, taxes, inactivity, SIP registration/NAT, and disclosed AI use.

### Provider-module fields

A generic SIP provider module needs:

- provider name
- registrar/domain and outbound proxy
- port and transport (UDP/TCP/TLS)
- username and auth username
- password stored locally, never in source or chat
- DID/caller ID and any portal “Send As” requirement
- dial format (`1NXXNXXXXXX` or E.164 `+1...`)
- registration expiry/keepalive
- PCMU payload and DTMF method
- NAT/STUN/public-address behaviour
- inbound DID-to-extension mapping
- emergency-number block kept in the app regardless of provider E911

No public account-creation API is needed for the recommended route; manual signup plus SIP credentials entered in the app is the lawful path.

### (c) Proof ordinary outbound still needs a paid carrier or own SIM

Every verified current route fell into one of four buckets:

1. **No PSTN:** iptel, Linphone free, OnSIP free, SIP Broker peering, Snikket, ENUM, ham radio without a trunk.
2. **Discontinued/unproven:** Callcentric free, IPComms free, iNum, TollFreeGateway, Alcazar free toll-free.
3. **Real PSTN but automation/headless not allowed or not offered:** JMP, Hushed, consumer apps, shared conference bridges.
4. **Real PSTN with SIP/API:** paid carriers, or software bridging an already-active SIM.

Toll-free-only free/credited termination inside Telnyx/BulkVS does not contradict this: the toll-free arrangement pays, and an account is still required. WebRTC and open-source stacks only change software/transport. Therefore, on current verified evidence, outbound to ordinary US numbers still requires a paid carrier account or a lawfully active SIM/eSIM line.

## Verified vs unproven

**Verified official/current:** Callcentric and IPComms free programs ended; didlogic has no US numbers; iptel/Linphone/OnSIP free are not PSTN lines; listed carrier prices and restrictions above; JMP automation ban; Hushed app pricing/no 911; Tello example plan.

**Unproven or incomplete:** TollFreeGateway and Alcazar free toll-free today; BulkVS current minimum/KYC/outbound/AI; Anveo exact outbound/AI; Flowroute minimum/AI; Callcentric, Zadarma, and consumer-SIM approval for this exact AI use; SignalWire exact taxes/verification/E911/leg stacking; exact phone Bluetooth/Android gateway compatibility; real NAT and two-way audio for any provider until an authorized test call.
