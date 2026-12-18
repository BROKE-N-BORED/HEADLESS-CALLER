package com.brokenbored.caller.core;

import java.io.IOException;
import java.io.UnsupportedEncodingException;
import java.net.URLEncoder;
import java.nio.charset.StandardCharsets;
import java.security.SecureRandom;
import java.util.ArrayList;
import java.util.Base64;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** Where an outside number comes from. Three honest routes, none selected
 *  by default:
 *
 *  1. The PC program — always there once paired, no number needed.
 *  2. A SIP login the user already has (any standard SIP provider;
 *     the 2026-12-16 hunt found no current free US DID - NUMBER-ROUTES.md): enter it once, the app
 *     configures itself.
 *  3. SignalWire — search, see the price, confirm, and only then buy.
 *
 *  Plus a clearly-labelled test provider for tests/test mode. No purchase
 *  call is ever made without an explicit confirmed tap, and a bought number
 *  is remembered before any later step so a failure can never buy twice. */
public final class CarrierProviders {
    private CarrierProviders() {}

    public interface CarrierProvider { String id(); }

    public interface NumberSeller extends CarrierProvider {
        List<NumberOffer> search(String areaCode) throws IOException;
        /** userConfirmedPurchase must be true — set only by the confirm tap. */
        LineConfig purchaseAndConfigure(NumberOffer offer, boolean userConfirmedPurchase) throws IOException;
    }

    /** Encrypted scratch space for a half-finished provisioning. */
    public interface PendingStore {
        Map<String, Object> load();
        void save(Map<String, Object> pending);
    }

    public static final class NumberOffer {
        public final String e164;
        public final String priceText;   // what the API said, or the checked list price, labelled
        public final String place;       // city/region if the API sent one
        public NumberOffer(String e164, String priceText, String place) {
            this.e164 = e164; this.priceText = priceText; this.place = place;
        }
    }

    public static final class LineConfig {
        public String provider, number, note = "";
        public SipAccount account;
        public boolean inboundConfirmed, testOnly;

        public Map<String, Object> toMap() {
            Map<String, Object> m = new LinkedHashMap<String, Object>();
            m.put("provider", provider); m.put("number", number); m.put("note", note);
            m.put("inbound_confirmed", inboundConfirmed); m.put("test_only", testOnly);
            if (account != null) m.put("sip", account.toMap());
            return m;
        }

        public static LineConfig fromMap(Map<String, Object> m) {
            if (m == null || (MiniJson.str(m, "number") == null && m.get("sip") == null)) return null;
            LineConfig l = new LineConfig();
            l.provider = MiniJson.str(m, "provider");
            l.number = MiniJson.str(m, "number") == null ? "" : MiniJson.str(m, "number");
            l.note = MiniJson.str(m, "note") == null ? "" : MiniJson.str(m, "note");
            l.inboundConfirmed = MiniJson.bool(m, "inbound_confirmed");
            l.testOnly = MiniJson.bool(m, "test_only");
            l.account = SipAccount.fromMap(MiniJson.asMap(m.get("sip")));
            return l;
        }
    }

    // ------------------------------------------------- already have a login

    public static final class ExistingSipProvider implements CarrierProvider {
        public String id() { return "existing-sip"; }

        /** server may be "sip.example.com" or "sip.example.com:5060". UDP
         *  unless the provider told the user to use TCP; media is RTP/UDP
         *  either way, which is what ordinary providers speak. */
        public static LineConfig configure(String server, String username, String password,
                                           String number, boolean tcp) {
            String host = server.trim().replaceFirst("(?i)^sips?:", "");
            int port = 5060;
            int colon = host.lastIndexOf(':');
            if (colon > 0 && host.substring(colon + 1).matches("\\d+")) {
                port = Integer.parseInt(host.substring(colon + 1));
                host = host.substring(0, colon);
            }
            if (host.length() == 0 || username.trim().length() == 0 || password.length() == 0)
                throw new IllegalArgumentException("Server, username and password are all needed.");
            LineConfig l = new LineConfig();
            l.provider = "existing-sip";
            l.number = number == null ? "" : number.trim();
            l.account = new SipAccount(host, port, host, username.trim(), password,
                    tcp ? "tcp" : "udp", "rtp-udp", null);
            l.inboundConfirmed = false;
            l.note = "Inbound depends on this provider; it is proven when a real call rings.";
            return l;
        }
    }

    // ------------------------------------------------------------ test only

    /** Fictional 555-01xx numbers, for tests and the labelled test mode.
     *  Never registered, never shown as a real number. */
    public static final class MockProvider implements NumberSeller {
        public String id() { return "mock-test"; }

        public List<NumberOffer> search(String areaCode) {
            String area = areaCode == null || !areaCode.trim().matches("\\d{3}") ? "302" : areaCode.trim();
            List<NumberOffer> offers = new ArrayList<NumberOffer>();
            for (int i = 0; i < 3; i++)
                offers.add(new NumberOffer("+1" + area + "55501" + (10 + i),
                        "TEST — no cost, not a real number", "test mode"));
            return offers;
        }

        public LineConfig purchaseAndConfigure(NumberOffer offer, boolean userConfirmedPurchase) {
            if (!userConfirmedPurchase) throw new IllegalStateException("purchase not confirmed");
            LineConfig l = new LineConfig();
            l.provider = id(); l.number = offer.e164; l.testOnly = true;
            l.account = new SipAccount("127.0.0.1", 5060, "test.invalid", "test", "test",
                    "udp", "rtp-udp", null);
            l.note = "Test number only. It cannot call anyone.";
            return l;
        }
    }

    // ------------------------------------------------------------ SignalWire

    /** SignalWire REST, from their official docs (checked 2026-12-16):
     *  Basic auth project_id:api_token on https://<space>.signalwire.com
     *  GET  /api/relay/rest/phone_numbers/search?areacode=&number_type=local
     *  POST /api/relay/rest/phone_numbers {"number":"+1..."}
     *  POST /api/relay/rest/endpoints/sip {username,password,caller_id,send_as}
     *  PUT  /api/relay/rest/phone_numbers/{id}
     *       {"call_handler":"relay_sip_endpoint","call_sip_endpoint_id":...}
     *  SIP domain <space>.sip.signalwire.com (WIFI-ACCOUNT-OPTIONS.md).
     *  Unproven against a live account: their newer Fabric API may require
     *  the subscriber form of SIP credential on some Spaces, and the exact
     *  SIP domain is shown in their dashboard — so the app accepts an
     *  override, remembers a bought number before configuring it, and says
     *  plainly if inbound routing was not confirmed. */
    public static final class SignalWireProvider implements NumberSeller {
        public static final String LIST_PRICE =
                "$0.50/month was SignalWire's listed US local number price when checked "
                + "Dec 15, 2026, plus minutes, taxes and fees. Their current price is the one that counts.";
        private final String restHost, spaceName, projectId, apiToken, sipServerOverride;
        private final PendingStore pending;

        public SignalWireProvider(String space, String projectId, String apiToken,
                                  String sipServerOverride, PendingStore pending) {
            String s = space.trim().replaceFirst("(?i)^https?://", "").replaceAll("/.*$", "");
            if (!s.contains(".")) s = s + ".signalwire.com";
            this.restHost = s.replace(".sip.signalwire.com", ".signalwire.com");
            this.spaceName = this.restHost.split("\\.")[0];
            this.projectId = projectId.trim();
            this.apiToken = apiToken.trim();
            this.sipServerOverride = sipServerOverride == null ? "" : sipServerOverride.trim();
            this.pending = pending;
        }

        public String id() { return "signalwire"; }
        public String sipServer() {
            return sipServerOverride.length() > 0 ? sipServerOverride : spaceName + ".sip.signalwire.com";
        }

        private Map<String, String> auth() {
            Map<String, String> h = new LinkedHashMap<String, String>();
            h.put("Authorization", "Basic " + Base64.getEncoder().encodeToString(
                    (projectId + ":" + apiToken).getBytes(StandardCharsets.UTF_8)));
            return h;
        }

        private String url(String path) { return "https://" + restHost + path; }

        public List<NumberOffer> search(String areaCode) throws IOException {
            String area = areaCode == null ? "" : areaCode.trim();
            String path = "/api/relay/rest/phone_numbers/search?number_type=local&max_results=10"
                    + (area.length() == 0 ? "" : "&areacode=" + encode(area));
            NetHttp.Resp r = NetHttp.request("GET", url(path), null, auth());
            if (!r.ok()) throw new IOException("Number search didn't work (" + r.errorLine() + ").");
            List<NumberOffer> offers = new ArrayList<NumberOffer>();
            for (Object item : MiniJson.asList(r.json.get("data"))) {
                Map<String, Object> m = MiniJson.asMap(item);
                String e164 = MiniJson.str(m, "e164", "number", "phone_number");
                if (e164 == null) continue;
                String price = MiniJson.str(m, "monthly_price", "price", "monthly_cost", "cost");
                String city = MiniJson.str(m, "city", "locality");
                String region = MiniJson.str(m, "region", "state");
                offers.add(new NumberOffer(e164,
                        price == null ? LIST_PRICE : "$" + price + "/month from SignalWire, plus minutes, taxes and fees.",
                        (city == null ? "" : city) + (region == null ? "" : (city == null ? "" : ", ") + region)));
            }
            return offers;
        }

        public boolean hasPendingPurchase() {
            return MiniJson.str(pending.load(), "number") != null;
        }

        public String pendingNumber() { return MiniJson.str(pending.load(), "number"); }

        public LineConfig purchaseAndConfigure(NumberOffer offer, boolean userConfirmedPurchase)
                throws IOException {
            if (!userConfirmedPurchase) throw new IllegalStateException("purchase not confirmed");
            Map<String, Object> state = pending.load();

            // 1. Buy — only if no earlier purchase is waiting to be set up.
            if (MiniJson.str(state, "number") == null) {
                Map<String, Object> body = new LinkedHashMap<String, Object>();
                body.put("number", offer.e164);
                NetHttp.Resp r = NetHttp.request("POST", url("/api/relay/rest/phone_numbers"), body, auth());
                if (!r.ok()) throw new IOException("SignalWire didn't sell that number (" + r.errorLine() + "). Nothing was set up.");
                state.put("number", first(MiniJson.str(r.json, "number", "e164"), offer.e164));
                state.put("number_id", MiniJson.str(r.json, "id"));
                pending.save(state);   // remembered BEFORE anything else can fail
            }
            String number = MiniJson.str(state, "number");

            // 2. SIP credential, send-as the bought number. Generated here,
            //    stored encrypted, never shown or logged.
            if (MiniJson.str(state, "sip_username") == null) {
                state.put("sip_username", "headless" + Digest.hex(3));
                state.put("sip_password", generatedPassword());
                pending.save(state);
            }
            if (MiniJson.str(state, "endpoint_id") == null) {
                Map<String, Object> body = new LinkedHashMap<String, Object>();
                body.put("username", state.get("sip_username"));
                body.put("password", state.get("sip_password"));
                body.put("caller_id", number);
                body.put("send_as", number);
                NetHttp.Resp r = NetHttp.request("POST", url("/api/relay/rest/endpoints/sip"), body, auth());
                if (!r.ok()) throw new IOException("Your number " + number + " is bought and saved, but the "
                        + "SIP login step failed (" + r.errorLine() + "). Tap setup again — it will not buy another number.");
                String id = MiniJson.str(r.json, "id");
                if (id == null) id = MiniJson.str(MiniJson.asMap(r.json.get("sip_endpoint")), "id");
                if (id == null) id = MiniJson.str(MiniJson.asMap(r.json.get("data")), "id");
                state.put("endpoint_id", id == null ? "" : id);
                pending.save(state);
            }

            // 3. Point the number's inbound calls at that SIP login.
            boolean inbound = false;
            String numberId = MiniJson.str(state, "number_id");
            String endpointId = MiniJson.str(state, "endpoint_id");
            if (numberId != null && endpointId != null && endpointId.length() > 0) {
                Map<String, Object> body = new LinkedHashMap<String, Object>();
                body.put("call_handler", "relay_sip_endpoint");
                body.put("call_sip_endpoint_id", endpointId);
                NetHttp.Resp r = NetHttp.request("PUT",
                        url("/api/relay/rest/phone_numbers/" + encode(numberId)), body, auth());
                inbound = r.ok();
            }

            LineConfig l = new LineConfig();
            l.provider = id();
            l.number = number;
            l.account = new SipAccount(sipServer(), 5060, sipServer(),
                    MiniJson.str(state, "sip_username"), MiniJson.str(state, "sip_password"),
                    "udp", "rtp-udp", null);
            l.inboundConfirmed = inbound;
            l.note = inbound ? "Inbound routing set at SignalWire; proven when a real call rings."
                    : "Number and SIP login are set, but inbound routing was not confirmed by SignalWire.";
            pending.save(new LinkedHashMap<String, Object>());
            return l;
        }

        private static String generatedPassword() {
            String alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789";
            SecureRandom r = new SecureRandom();
            StringBuilder s = new StringBuilder();
            for (int i = 0; i < 24; i++) s.append(alphabet.charAt(r.nextInt(alphabet.length())));
            return s.toString();
        }

        private static String encode(String s) {
            try { return URLEncoder.encode(s, "UTF-8"); }
            catch (UnsupportedEncodingException e) { return s; }
        }

        private static String first(String a, String b) { return a != null ? a : b; }
    }
}
