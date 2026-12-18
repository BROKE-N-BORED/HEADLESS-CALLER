import com.brokenbored.caller.core.*;

import java.io.IOException;
import java.io.InputStream;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.concurrent.*;

/** Plain-JVM tests: no Android SDK, no JUnit, no network beyond 127.0.0.1.
 *  Includes a fake PC server speaking caller/wifi_server.py's wire shape
 *  (SIP/TCP digest REGISTER/INVITE, passive RTP/TCP relay) and drives the
 *  real engine through register, outgoing call, DTMF, hangup, incoming
 *  call and remote hangup. */
public final class CoreTests {
    static int checks;
    static void ok(boolean cond, String what) {
        checks++;
        if (!cond) throw new AssertionError("FAILED: " + what);
        System.out.println("  ok  " + what);
    }

    public static void main(String[] args) throws Exception {
        unit();
        loopback();
        System.out.println("\nALL " + checks + " CHECKS PASSED");
    }

    static void unit() {
        System.out.println("unit");
        // mu-law vectors taken from Python audioop (what the PC program uses)
        ok((MuLaw.encodeSample(0) & 0xFF) == 0xFF, "mulaw 0 -> ff");
        ok((MuLaw.encodeSample(1000) & 0xFF) == 0xCE, "mulaw 1000 -> ce");
        ok((MuLaw.encodeSample(-1000) & 0xFF) == 0x4E, "mulaw -1000 -> 4e");
        ok((MuLaw.encodeSample(32767) & 0xFF) == 0x80, "mulaw max -> 80");
        ok((MuLaw.encodeSample(-32768) & 0xFF) == 0x00, "mulaw min -> 00");
        ok(MuLaw.decodeSample((byte) 0xFF) == 0 && MuLaw.decodeSample((byte) 0x00) == -32124
                && MuLaw.decodeSample((byte) 0x80) == 32124, "mulaw decode vectors");
        ok(Math.abs(MuLaw.decodeSample(MuLaw.encodeSample(5000)) - 5000) < 300, "mulaw round trip");

        // Digest vector cross-checked with Python hashlib (what the PC program computes)
        String ha1 = Digest.hash("MD5", "Mufasa:testrealm@host.com:Circle Of Life");
        String ha2 = Digest.hash("MD5", "GET:/dir/index.html");
        ok(Digest.hash("MD5", ha1 + ":dcd98b7102dd2f0e8dff1d0f600bfb0c093:00000001:0a4f113b:auth:" + ha2)
                .equals("2726108a386d90157236b7e540daa2d9"), "digest response matches Python hashlib");
        SipAccount cfg = new SipAccount("h", 5060, "home", "phone", "secret", "tcp", "rtp-tcp", null);
        String auth = Digest.authorization(cfg,
                "Digest realm=\"home\", nonce=\"abc\", algorithm=MD5, qop=\"auth\"", "REGISTER", "sip:home");
        Map<String, String> p = Digest.params(auth);
        String want = Digest.hash("MD5", Digest.hash("MD5", "phone:home:secret") + ":abc:00000001:"
                + p.get("cnonce") + ":auth:" + Digest.hash("MD5", "REGISTER:sip:home"));
        ok(want.equals(p.get("response")), "digest authorization header verifies");

        SipMessage m = new SipMessage(("INVITE sip:phone@home SIP/2.0\r\nv: SIP/2.0/TCP 1.2.3.4:5060;branch=z\r\n"
                + "f: <sip:program@home>;tag=a\r\nt: <sip:phone@home>\r\ni: x@y\r\nCSeq: 1 INVITE\r\n"
                + "Content-Length: 5\r\n\r\nhello").getBytes(StandardCharsets.UTF_8));
        ok(m.method().equals("INVITE") && m.header("call-id").equals("x@y") && m.body.equals("hello"),
                "SIP parse with compact headers");
        ok(SipMessage.userOf(m.header("from")).equals("program"), "SIP user part");

        String sdp = Sdp.offer("192.168.1.9", 40000, true);
        ok(sdp.contains("m=audio 40000 TCP/RTP/AVP 0 101") && sdp.contains("a=setup:passive"),
                "SDP matches the PC server's passive RTP/TCP");
        Sdp.Media media = Sdp.parse(sdp);
        ok(media.pcmu && media.dtmf && media.port == 40000, "SDP parse");

        byte[] rtp = MediaSession.rtpPacket(0, true, 0x1234, 160, 7, new byte[160]);
        ok(rtp.length == 172 && (rtp[0] & 0xFF) == 0x80 && (rtp[1] & 0xFF) == 0x80
                && (rtp[2] & 0xFF) == 0x12 && (rtp[3] & 0xFF) == 0x34, "RTP header");

        Map<String, Object> json = MiniJson.asMap(MiniJson.parse(
                "{\"a\":1,\"b\":[true,null,\"x\\ny\"],\"c\":{\"d\":2.5}}"));
        ok(MiniJson.integer(json, "a") == 1 && MiniJson.asList(json.get("b")).size() == 3, "JSON parse");
        ok(MiniJson.parse(MiniJson.write(json)).toString().contains("x"), "JSON round trip");

        ok(Destinations.isEmergency("911") && Destinations.isEmergency("+1 911")
                && Destinations.isEmergency("988") && !Destinations.isEmergency("+13025550100"),
                "emergency numbers blocked");
        boolean refused = false;
        try { Destinations.check("911"); } catch (IllegalArgumentException e) { refused = true; }
        ok(refused, "dialling 911 refused with a plain reason");
        ok(Destinations.looksLikeExtension("program") && !Destinations.looksLikeExtension("+13025550100"),
                "extension vs outside number");

        PairingClient.Pc pc = PairingClient.parsePayload(
                "{\"type\":\"headless-caller-pair\",\"host\":\"192.168.1.5\",\"sip_port\":5060,"
                + "\"pair_port\":5063,\"domain\":\"home\",\"code\":\"123456\"}");
        ok(pc.host.equals("192.168.1.5") && pc.sipPort == 5060 && pc.code.equals("123456"), "pairing payload");
        ok(PairingClient.parsePayload("{\"ip\":\"10.0.0.2\",\"sipPort\":5061}").sipPort == 5061,
                "pairing payload tolerant field names");

        CarrierProviders.MockProvider mock = new CarrierProviders.MockProvider();
        List<CarrierProviders.NumberOffer> offers = mock.search("302");
        ok(offers.size() == 3 && offers.get(0).e164.contains("55501"), "mock numbers are fictional 555-01xx");
        boolean guarded = false;
        try { mock.purchaseAndConfigure(offers.get(0), false); } catch (IllegalStateException e) { guarded = true; }
        ok(guarded, "no purchase without a confirmed tap");
        ok(mock.purchaseAndConfigure(offers.get(0), true).testOnly, "mock line is test-only");

        CarrierProviders.LineConfig line = CarrierProviders.ExistingSipProvider.configure(
                "sip.example.com:5062", "user", "pw", "+13025550100", false);
        ok(line.account.port == 5062 && line.account.transport.equals("udp")
                && line.account.mediaTransport.equals("rtp-udp"), "existing SIP login auto-configured");

        CarrierProviders.SignalWireProvider sw = new CarrierProviders.SignalWireProvider(
                "myspace", "project", "token", "", new CarrierProviders.PendingStore() {
                    Map<String, Object> s = new LinkedHashMap<String, Object>();
                    public Map<String, Object> load() { return s; }
                    public void save(Map<String, Object> p) { s = p; }
                });
        ok(sw.sipServer().equals("myspace.sip.signalwire.com"), "SignalWire space -> SIP domain");
        ok(!cfg.toString().contains("secret"), "password never in a string form");
    }

    // ------------------------------------------------------------ loopback

    static final class FakeAudio implements AudioIo {
        volatile long heardSamples;
        public void start() {}
        public short[] readFrame() { short[] f = new short[FRAME]; Arrays.fill(f, (short) 1000); return f; }
        public void write(short[] pcm) { heardSamples += pcm.length; }
        public void stop() {}
    }

    static void loopback() throws Exception {
        System.out.println("loopback vs fake PC server (wifi_server.py wire shape)");
        FakePc pc = new FakePc();
        final List<String> events = Collections.synchronizedList(new ArrayList<String>());
        final FakeAudio audio = new FakeAudio();
        SipEngine engine = new SipEngine("program",
                new SipAccount("127.0.0.1", pc.port, "home", "phone", "test-password", "tcp", "rtp-tcp", null),
                new SipEngine.Listener() {
                    public void registration(SipEngine e, boolean ok, String d) { events.add("reg:" + ok); }
                    public void incoming(SipEngine e, SipEngine.Call c) { events.add("incoming:" + c.peer); }
                    public void callChanged(SipEngine e, SipEngine.Call c) { events.add("state:" + c.state); }
                    public void callEnded(SipEngine e, SipEngine.Call c) { events.add("ended:" + c.endReason); }
                },
                new SipEngine.AudioFactory() { public AudioIo create() { return audio; } });

        Thread server = new Thread(pc);
        server.setDaemon(true); server.start();
        engine.connect();
        ok(engine.registered() && pc.digestVerified, "REGISTER with verified MD5 digest (qop=auth)");

        engine.dial("program");
        waitFor(new Cond() { public boolean yes() { return engine.call() != null
                && engine.call().state == SipEngine.State.CONNECTED; } }, "outgoing connected");
        ok(pc.inviteDigestVerified, "INVITE digest challenge answered");
        ok(engine.dtmf('5'), "DTMF queued");
        waitFor(new Cond() { public boolean yes() { return pc.rtpAudio > 5 && pc.rtpDtmf >= 4; } },
                "RTP/TCP audio + RFC 4733 DTMF reached the relay");
        waitFor(new Cond() { public boolean yes() { return audio.heardSamples > 800; } },
                "relay audio heard on the phone");
        engine.hangup();
        waitFor(new Cond() { public boolean yes() { return pc.byeSeen; } }, "BYE sent");

        pc.ringPhone();
        waitFor(new Cond() { public boolean yes() { return engine.call() != null
                && engine.call().state == SipEngine.State.INCOMING; } }, "incoming call from program");
        ok(engine.call().peer.equals("program"), "incoming caller labelled");
        engine.answer();
        waitFor(new Cond() { public boolean yes() { return pc.incomingMedia; } },
                "answered: 200 SDP, relay connected to our passive listener");
        long before = audio.heardSamples;
        waitFor(new Cond() { public boolean yes() { return audio.heardSamples > before + 800; } },
                "incoming audio heard");
        pc.hangUp();
        waitFor(new Cond() { public boolean yes() { return engine.call() == null; } }, "remote BYE ended the call");
        ok(events.toString().contains("incoming:program"), "listener events fired");
        engine.close();
        pc.close();
    }

    interface Cond { boolean yes(); }
    static void waitFor(Cond c, String what) throws Exception {
        long deadline = System.currentTimeMillis() + 10000;
        while (System.currentTimeMillis() < deadline) {
            if (c.yes()) { ok(true, what); return; }
            Thread.sleep(25);
        }
        ok(false, what + " (timed out)");
    }

    /** Just enough of caller/wifi_server.py: digest REGISTER/INVITE, media
     *  relay connecting to the phone's passive listener, BYE both ways. */
    static final class FakePc implements Runnable {
        final ServerSocket server;
        final int port;
        Socket socket, media;
        final BlockingQueue<SipMessage> inbox = new LinkedBlockingQueue<SipMessage>();
        volatile boolean digestVerified, inviteDigestVerified, byeSeen, incomingMedia;
        volatile int rtpAudio, rtpDtmf;
        SipMessage incomingInvite;

        FakePc() throws IOException {
            server = new ServerSocket(0, 5, java.net.InetAddress.getByName("127.0.0.1"));
            port = server.getLocalPort();
        }

        public void run() {
            try {
                socket = server.accept();
                Thread reader = new Thread(new Runnable() { public void run() { readLoop(); } });
                reader.setDaemon(true); reader.start();
                // REGISTER: challenge, then verify
                SipMessage reg = expect("REGISTER");
                challenge(reg);
                reg = expect("REGISTER");
                digestVerified = verify(reg, "REGISTER");
                respond(reg, 200, "OK", "", null);
                // INVITE: challenge, ACK, authed INVITE, connect media, 200
                SipMessage invite = expect("INVITE");
                challenge(invite);
                expect("ACK");
                invite = expect("INVITE");
                inviteDigestVerified = verify(invite, "INVITE");
                respond(invite, 180, "Ringing", "", null);
                connectMedia(invite.body);
                respond(invite, 200, "OK", Sdp.offer("127.0.0.1", port, true),
                        "Contact: <sip:program@127.0.0.1:" + port + ";transport=tcp>");
                expect("ACK");
                SipMessage bye = expect("BYE");
                byeSeen = true;
                respond(bye, 200, "OK", "", null);
                if (media != null) media.close();
            } catch (Exception e) {
                System.out.println("fake PC: " + e);
            }
        }

        void ringPhone() throws Exception {
            String sdp = Sdp.offer("127.0.0.1", port, true);
            String invite = "INVITE sip:phone@home SIP/2.0\r\n"
                    + "Via: SIP/2.0/TCP 127.0.0.1:" + port + ";branch=z9hG4bKtest;rport\r\n"
                    + "Max-Forwards: 69\r\nFrom: <sip:program@home>;tag=servertag\r\n"
                    + "To: <sip:phone@home>\r\nCall-ID: in1@wifi-server\r\nCSeq: 1 INVITE\r\n"
                    + "Contact: <sip:program@127.0.0.1:" + port + ";transport=tcp>\r\n"
                    + "Content-Type: application/sdp\r\nContent-Length: " + sdp.length() + "\r\n\r\n" + sdp;
            incomingInvite = new SipMessage(invite.getBytes(StandardCharsets.UTF_8));
            send(invite);
            Thread t = new Thread(new Runnable() {
                public void run() {
                    try {
                        SipMessage msg;
                        do { msg = inbox.poll(10, TimeUnit.SECONDS); }
                        while (msg != null && msg.status() < 200);
                        if (msg != null && msg.status() == 200) {
                            connectMedia(msg.body);
                            incomingMedia = true;
                            send("ACK sip:phone@home SIP/2.0\r\nVia: SIP/2.0/TCP 127.0.0.1:" + port
                                    + ";branch=z9hG4bKack;rport\r\nMax-Forwards: 69\r\n"
                                    + "From: <sip:program@home>;tag=servertag\r\nTo: " + msg.header("to")
                                    + "\r\nCall-ID: in1@wifi-server\r\nCSeq: 1 ACK\r\nContent-Length: 0\r\n\r\n");
                        }
                    } catch (Exception e) { System.out.println("fake PC ring: " + e); }
                }
            });
            t.setDaemon(true); t.start();
        }

        void hangUp() {
            send("BYE sip:phone@home SIP/2.0\r\nVia: SIP/2.0/TCP 127.0.0.1:" + port
                    + ";branch=z9hG4bKbye;rport\r\nMax-Forwards: 69\r\n"
                    + "From: <sip:program@home>;tag=servertag\r\nTo: <sip:phone@home>\r\n"
                    + "Call-ID: in1@wifi-server\r\nCSeq: 2 BYE\r\nContent-Length: 0\r\n\r\n");
        }

        void connectMedia(String sdp) throws Exception {
            Sdp.Media m = Sdp.parse(sdp);
            media = new Socket(m.ip, m.port);
            final Socket s = media;
            Thread recv = new Thread(new Runnable() {
                public void run() {
                    try {
                        java.io.DataInputStream in = new java.io.DataInputStream(s.getInputStream());
                        while (true) {
                            int n = in.readUnsignedShort();
                            byte[] p = new byte[n]; in.readFully(p);
                            if ((p[1] & 0x7F) == 0) rtpAudio++;
                            if ((p[1] & 0x7F) == 101 && p[12] == 5) rtpDtmf++;
                        }
                    } catch (IOException ignored) {}
                }
            });
            recv.setDaemon(true); recv.start();
            Thread send = new Thread(new Runnable() {
                public void run() {
                    try {
                        for (int i = 0; i < 500; i++) {
                            byte[] p = MediaSession.rtpPacket(0, i == 0, i, i * 160, 99,
                                    MuLaw.encode(new short[160], 160));
                            s.getOutputStream().write((p.length >> 8) & 0xFF);
                            s.getOutputStream().write(p.length & 0xFF);
                            s.getOutputStream().write(p);
                            s.getOutputStream().flush();
                            Thread.sleep(20);
                        }
                    } catch (Exception ignored) {}
                }
            });
            send.setDaemon(true); send.start();
        }

        boolean verify(SipMessage msg, String method) {
            Map<String, String> p = Digest.params(msg.header("authorization"));
            String ha1 = Digest.hash("MD5", "phone:home:test-password");
            String ha2 = Digest.hash("MD5", method + ":" + p.get("uri"));
            return Digest.hash("MD5", ha1 + ":" + p.get("nonce") + ":" + p.get("nc") + ":"
                    + p.get("cnonce") + ":auth:" + ha2).equals(p.get("response"));
        }

        void challenge(SipMessage msg) {
            respond(msg, 401, "Unauthorized", "",
                    "WWW-Authenticate: Digest realm=\"home\", nonce=\"testnonce\", algorithm=MD5, qop=\"auth\"");
        }

        void respond(SipMessage msg, int code, String reason, String body, String extra) {
            String to = msg.header("to");
            if (!to.contains(";tag=")) to += ";tag=servertag";
            StringBuilder s = new StringBuilder("SIP/2.0 " + code + " " + reason + "\r\n");
            for (String v : msg.all("via")) s.append("Via: ").append(v).append("\r\n");
            s.append("From: ").append(msg.header("from")).append("\r\nTo: ").append(to)
             .append("\r\nCall-ID: ").append(msg.header("call-id"))
             .append("\r\nCSeq: ").append(msg.header("cseq")).append("\r\n");
            if (extra != null) s.append(extra).append("\r\n");
            if (body.length() > 0) s.append("Content-Type: application/sdp\r\n");
            s.append("Content-Length: ").append(body.length()).append("\r\n\r\n").append(body);
            send(s.toString());
        }

        SipMessage expect(String method) throws Exception {
            long deadline = System.currentTimeMillis() + 10000;
            while (System.currentTimeMillis() < deadline) {
                SipMessage m = inbox.poll(500, TimeUnit.MILLISECONDS);
                if (m != null) System.out.println("fake PC saw " + m.start);
                if (m != null && m.method().equals(method)) return m;
                if (m != null && m.status() == 0)
                    System.out.println("fake PC skipped " + m.start + " waiting for " + method);
            }
            throw new AssertionError("fake PC never saw " + method);
        }

        synchronized void send(String text) {
            try {
                socket.getOutputStream().write(text.getBytes(StandardCharsets.UTF_8));
                socket.getOutputStream().flush();
            } catch (IOException e) { throw new RuntimeException(e); }
        }

        void readLoop() {
            try {
                InputStream in = socket.getInputStream();
                StringBuilder buffer = new StringBuilder();
                byte[] chunk = new byte[8192];
                while (true) {
                    int head = buffer.indexOf("\r\n\r\n");
                    if (head < 0) {
                        int n = in.read(chunk);
                        if (n < 0) return;
                        buffer.append(new String(chunk, 0, n, StandardCharsets.UTF_8));
                        continue;
                    }
                    int length = 0;
                    for (String line : buffer.substring(0, head).split("\r\n"))
                        if (line.toLowerCase().startsWith("content-length:"))
                            length = Integer.parseInt(line.substring(15).trim());
                    if (buffer.length() < head + 4 + length) {
                        int n = in.read(chunk);
                        if (n < 0) return;
                        buffer.append(new String(chunk, 0, n, StandardCharsets.UTF_8));
                        continue;
                    }
                    String raw = buffer.substring(0, head + 4 + length);
                    buffer.delete(0, head + 4 + length);
                    inbox.offer(new SipMessage(raw.getBytes(StandardCharsets.UTF_8)));
                }
            } catch (IOException ignored) {}
        }

        void close() throws IOException { server.close(); if (socket != null) socket.close(); }
    }
}
