# Real WiFi Calling Account Options

Checked on official provider pages: **2026-12-15**

No account was created, no personal information was submitted, and no call was placed.

## Bottom line

**Best first choice: SignalWire**, if its account verification does not block signup.

- SignalWire's published minimum to leave Trial Mode and become a real funded account is **$5**, with a credit card on file. This is not using a trial as the answer; trial SIP endpoints cannot place outbound calls.
- **Practical cash to first call: fund $7, not exactly $5.** Auto Top-Up is required, its minimum threshold is $5, and its minimum top-up is $10. Funding exactly $5 and then buying a number would drop the balance below the threshold and may trigger a $10 top-up. A $7 start covers the published $0.50 local number, a short test call, and the $0.75 E911 charge if the portal requires it, while staying above $5 — before any unpublished setup fee or later taxes/regulatory fees.
- Published usage is pennies: US local number **$0.50/month**, ordinary US outbound PSTN **$0.0080/minute**, and SIP **$0.0030/minute**. SignalWire's pricing page does not clearly say whether a SIP credential calling an ordinary number is charged only the PSTN leg or both legs, so budget **up to $0.0110/minute** until the first real bill proves it. A five-minute call is therefore about **4 to 5.5 cents**, before taxes, high-cost-area access fees, or short-call surcharges.
- The first real test must be a consented call to Joshua himself, with the program's fixed AI and recording disclosure. Disclosure alone does not make unsolicited third-party AI calls lawful or allowed by a provider.

## Cheapest real options first

### 1. SignalWire — cheapest and simplest published start

**What it gives:** a real US local number, standard SIP credentials, and outbound calling to ordinary US numbers.

**Published prices**

- Minimum funding to exit Trial Mode: **$5**
- Recommended practical first funding: **$7** (reason above)
- US local number: **$0.50/month**
- US local PSTN outbound: **$0.0080/minute**
- US local PSTN inbound: **$0.0066/minute**
- SIP inbound/outbound: **$0.0030/minute** (whether this stacks with PSTN for our exact call is not stated clearly)
- E911: **$0.75/month** listed; whether it is required for this exact outbound SIP setup was not settled on the public pages opened
- Taxes and regulatory fees are calculated monthly from prior-month usage and the billing address, so they are extra and not known in advance
- Hawaii, Alaska, and high-rate centers may cost more
- Short/abandoned-call and low average-duration surcharges exist in the Cloud Agreement; keep the first consented test over 90 seconds and do not make repeated very short calls

**What Joshua must provide**

- Email address and password, a Space name, and a project name
- A credit card and billing address; debit/prepaid acceptance is not confirmed on the pages opened
- Possibly account verification if prompted. SignalWire says phone-number purchases and outbound calling may require verification, but the public pages opened do not say exactly whether that means government ID, a mobile phone, company details, or something else. Do not assume “no ID” or “no phone verification.”
- Skip optional CNAM name registration for the first call; personal-name CNAM may require a copy of ID.

**SIP fit with our code**

- Good on paper: the SIP domain is of the form `your-space.sip.signalwire.com`, the credential has a username/password, transport can be UDP, TCP, or TLS, and media encryption can be optional.
- Our code has no TLS/SIPS or SRTP, so choose **UDP** and **encryption optional**.
- The `From` user stays the SIP credential username. The purchased number is selected in SignalWire's **Send As** field; the program does not spoof caller ID.
- Still unproven: a real SignalWire registration/call, PCMU/codec selection in the live portal, home NAT audio, and whether both SIP and PSTN legs are billed.

**AI/automation rules**

- SignalWire's TCPA guidance treats AI-generated voice as an artificial voice and calls for consent records, AI disclosure at the opening, lawful hours/frequency, opt-out handling, and audit logs.
- Its Cloud Agreement bans robocalls, unsolicited marketing, spam, fraud, harassment, and forged caller ID.
- That supports a disclosed, consented, one-at-a-time assistant call. It is not permission for cold unsolicited calls just because they are disclosed.

### 2. Telnyx — clearest AI policy, more verification

**Published prices**

- Minimum payment: **$10**
- Local number: **from $1/month**; a possible activation/setup fee was not settled on the current pricing page opened
- US outbound local: **starting at $0.005/minute**
- US inbound local: **starting at $0.0032/minute**
- Emergency calling listed at **$1.50/month per number**
- No platform fee or contract on the pricing page; taxes and carrier passthrough vary
- “Starting at” does not mean every US destination costs that rate

**What Joshua must provide for the Paid tier**

- Verified email
- Fraud review through LinkedIn/GitHub verification or Telnyx's evaluation
- A verified mobile number that can receive an SMS or voice challenge
- Payment by credit/debit card according to the tier table (the prerequisites also mention PayPal)
- Active two-factor authentication
- A physical service address
- Payment-method review can take up to 48 hours excluding weekends, and further KYC may be required if review is unsuccessful. Full KYC is listed for the higher Verified tier, not as the normal Paid-tier step.

**SIP fit**

- Credential username/password SIP trunking works with dynamic IP, and outbound does not require active registration; Telnyx challenges the INVITE with digest authentication.
- Caller-ID validation is strict. The likely configuration for our code is the assigned DID as the identity username, the SIP credential as the separate auth username, and registration before the call turned off. That is an inference from the code and docs, not a proven Telnyx test.

**AI/automation rules**

- Telnyx's Acceptable Use Policy explicitly says conversational AI or other automated voice that identifies itself is not prohibited.
- Unsolicited calls remain prohibited whether human or AI, and AI must not mislead anyone into believing it is a live human.
- Telnyx does not pre-approve a use case as legally compliant.

### 3. VoIP.ms — only with written clarification first

**Published prices**

- Minimum deposit: **$15**
- Local voice number: **starting at $1.10/month plus $0.40 one-time**
- Make calls: **starting at $0.005/minute** on the public pricing page; receive calls **$0.009/minute**
- Enhanced 911: **$1.50/month plus $1.50 one-time** on the pricing page
- North America billing is 60-second increments with a 60-second minimum
- A $5 minimum balance may be required to avoid suspension, generally on 30 days' notice except fraud/abuse/legal risk
- DID disconnect fee: **$2 per number**

**Blocker**

- The Terms require pre-authorization for telemarketing of any nature, including automated dialers and dialer traffic, and outbound traffic must normally maintain at least 70% answer-seizure ratio and average duration over 90 seconds.
- A consented personal assistant is not ordinary telemarketing, but it is software-originated calling. Do not start here without written pre-authorization for this exact disclosed, one-at-a-time use.
- Exact signup ID/phone verification was not established from the public pages opened.

### 4. Plivo — cheap minutes, expensive and harder start

**Published prices**

- Minimum card/ACH recharge: **$25**, plus a **3% card gateway fee** (about $25.75 cash if the fee is added on top)
- US local number: **$0.50/month**
- US local outbound: **$0.0046/minute** for the detailed United States rate; Alaska and Hawaii are much higher
- Local inbound: **$0.0028/minute**
- US/Canada billing interval: 6/6
- Taxes/fees and any number setup charge were not settled on the pages opened

**What Joshua must provide**

- Name, business-domain work email (personal Gmail/Yahoo and disposable domains are not accepted), password, email verification, and valid phone-number verification
- No VPN during onboarding; two-factor authentication is mandatory
- Signups may be held after telecom-compliance risk assessment

**SIP fit and AI rules**

- Standard SIP with username/password credentials, PCMU/PCMA, and RFC 2833 DTMF, but **REGISTER is not supported**. Our code can skip registration for outbound; inbound to a home PC behind NAT is likely harder.
- A Plivo number is required as caller ID for outbound calls.
- Plivo's TCPA guidance treats AI voice as artificial voice: mobile numbers need prior express consent in most cases, telemarketing needs prior express written consent, and identification/callback rules apply. A business landline is treated differently under the federal rules it summarizes, but the program cannot assume a number is a landline, and state, recording, and provider rules still matter.

## Not ranked as ready

- **BulkVS / Bulk Solutions:** public pages opened showed very cheap inbound/number headline rates, but did not publish the current ordinary outbound rate, minimum deposit, eligibility/verification, taxes, or AI/automated-traffic rules. Old hosted figures were not used as current.
- **TextNow, Google Voice, and similar consumer apps:** excluded. No lawful official SIP/API path for this headless caller was found, and locked-app automation is not an option.
- **Trials and trial credits:** not presented as the answer.

## Exact next steps, if Joshua chooses SignalWire

1. Joshua creates the SignalWire account himself in the browser: email, password, Space name, project name. Card details and passwords never go in chat or code.
2. If verification is prompted, stop and read exactly what it asks for before providing anything beyond the published signup steps.
3. Add the credit card and fund **$7**. Set Auto Top-Up to the minimums if offered: $5 threshold, $10 top-up. Understand that dropping to the threshold can charge the card $10.
4. Buy one US local number. Skip CNAM. Add E911 only if the portal requires it for the chosen setup; our caller blocks emergency numbers either way.
5. Create one SIP credential: **UDP**, **media encryption optional**, outbound calling to ordinary numbers enabled if the portal shows that choice, and **Send As** set to the purchased number. Confirm PCMU is allowed if codec choices are shown.
6. Enter the SIP domain, credential username, and credential password only in a private local setup on the Mint PC. Before handoff, the program needs a click/GUI setup screen for this; Joshua should not be handed terminal steps.
7. Run the first test from the Mint PC, not this sandbox, because the sandbox blocks UDP sending. Call only Joshua himself, with his consent, fixed AI/recording disclosure on, and keep the conversation over 90 seconds.
8. Check two-way audio, recording, transcript, caller ID shown on the phone, and the SignalWire bill. The bill settles whether SIP and PSTN legs stack and what taxes/fees actually appear.
9. If there is one-way or no audio, that is likely our NAT handling, not proof the account is bad: the code currently puts the local IP in Via/Contact/SDP and has no STUN/TURN/public-IP override. Fix and retest before any third-party use.
10. Before any call to another person or business, settle consent and provider permission for that exact call type. One-at-a-time and disclosed does not by itself make an unsolicited AI call lawful.

## What remains unproven

- No real provider registration, PSTN call, UDP/NAT audio, caller-ID display, or human turn-taking has been tested. Our SIP provider mode is mock-tested only.
- SignalWire's exact verification prompt, debit/prepaid acceptance, number setup fee, E911 requirement, combined SIP+PSTN billing, and taxes are not published clearly enough to promise.
- Telnyx number activation, Plivo taxes/setup, and VoIP.ms signup verification remain unresolved on the public pages opened.
- No provider here gives a permanently free real US number and outbound ordinary-number calling. The software is ours; the phone-network account still costs real money.

## Official sources opened 2026-12-15

### SignalWire

- https://signalwire.com/pricing
- https://signalwire.com/docs/platform/trial-mode
- https://signalwire.com/docs/platform/auto-top-up
- https://signalwire.com/docs/platform/signing-up-for-a-space
- https://signalwire.com/docs/server-sdks/guides/account-setup
- https://signalwire.com/docs/platform/voice/sip
- https://signalwire.com/docs/platform/voice/how-to-set-caller-id-or-cnam
- https://signalwire.com/docs/platform/compliance/tcpa
- https://signalwire.com/docs/platform/taxes-and-surcharges
- https://info.signalwire.com/hubfs/PDFs/SignalWire-Cloud-Agreement.pdf

### Telnyx

- https://telnyx.com/pricing/elastic-sip
- https://telnyx.com/pricing/numbers
- https://developers.telnyx.com/docs/account-setup/account-upgrade
- https://developers.telnyx.com/docs/account-setup/levels-and-capabilities/paid
- https://support.telnyx.com/en/articles/1130595-account-verification
- https://support.telnyx.com/en/articles/4280500-billing-setup-billing-groups
- https://developers.telnyx.com/docs/voice/sip-trunking/authentication/credential-types
- https://developers.telnyx.com/docs/voice/sip-trunking/configuration/caller-id-policy
- https://telnyx.com/acceptable-use-policy

### VoIP.ms

- https://voip.ms/pricing
- https://voip.ms/terms-of-service
- https://voip.ms/acceptable-use-policy

### Plivo

- https://www.plivo.com/sip-trunking/pricing/us/
- https://www.plivo.com/docs/faq/billing-and-invoices/payments
- https://www.plivo.com/docs/faq/account/account-management
- https://www.plivo.com/docs/sip-trunking/concepts/technical-specifications
- https://www.plivo.com/docs/sip-trunking/deploy/us-tcpa-dnc-compliance

### BulkVS

- https://www.bulkvs.com/direct-inward-dialing-did
- https://www.bulkvs.com/pricing.html
