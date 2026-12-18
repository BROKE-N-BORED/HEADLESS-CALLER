package com.brokenbored.caller.core;

import java.io.IOException;
import java.io.InputStream;
import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.NetworkInterface;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Enumeration;
import java.util.List;
import java.util.UUID;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.TimeUnit;

/** One registered SIP line: REGISTER with digest auth and refresh, outgoing
 *  and incoming calls, ACK/BYE/CANCEL, REFER, DTMF. SIP over TCP for the PC
 *  program (caller/wifi_server.py), SIP over UDP with retransmission for
 *  ordinary providers. One call at a time per line, like a handset.
 *
 *  No TLS/SIPS, no SRTP, no STUN/TURN, no video, no call waiting — said
 *  plainly in the README rather than faked here. Credentials never log. */
public final class SipEngine {
    public enum State { DIALING, RINGING, INCOMING, CONNECTED, ENDED }

    public interface Listener {
        void registration(SipEngine engine, boolean ok, String detail);
        void incoming(SipEngine engine, Call call);
        void callChanged(SipEngine engine, Call call);
        void callEnded(SipEngine engine, Call call);
    }

    public interface AudioFactory { AudioIo create(); }

    public static final class Call {
        public final String peer;
        public final boolean incoming;
        public volatile State state;
        public final long startedAt = System.currentTimeMillis();
        public volatile long connectedAt;
        public volatile String endReason = "";
        // dialog internals
        String callId, ourTag, remoteTag = "", uri, dialogTarget, inviteBranch;
        int localCseq, inviteCseq;
        List<String> routes = new ArrayList<String>();
        SipMessage invite;
        MediaSession media;
        volatile boolean ended;
        Call(String peer, boolean incoming) { this.peer = peer; this.incoming = incoming; }
        public long seconds() {
            return connectedAt == 0 ? 0 : (System.currentTimeMillis() - connectedAt) / 1000;
        }
    }

    private static final int EXPIRES = 300;
    private final String name;
    private final SipAccount cfg;
    private final Listener listener;
    private final AudioFactory audioFactory;
    private final ConcurrentHashMap<String, LinkedBlockingQueue<SipMessage>> pending =
            new ConcurrentHashMap<String, LinkedBlockingQueue<SipMessage>>();
    private Socket tcp;
    private DatagramSocket udp;
    private InetSocketAddress server;
    private String localIp;
    private int localPort;
    private volatile boolean closed, registered;
    private volatile Call current;
    private final String registerCallId = UUID.randomUUID() + "@headless-caller-phone";
    private final String registerTag = Digest.hex(4);
    private int registerCseq;

    public SipEngine(String name, SipAccount cfg, Listener listener, AudioFactory audioFactory) {
        this.name = name; this.cfg = cfg; this.listener = listener; this.audioFactory = audioFactory;
    }

    public String name() { return name; }
    public SipAccount account() { return cfg; }
    public boolean registered() { return registered; }
    public Call call() { return current; }

    // ------------------------------------------------------------ transport

    public void connect() throws IOException {
        server = new InetSocketAddress(InetAddress.getByName(cfg.host), cfg.port);
        if (cfg.tcp()) {
            tcp = new Socket();
            tcp.connect(server, 10000);
            tcp.setTcpNoDelay(true);
            localIp = tcp.getLocalAddress().getHostAddress();
            localPort = tcp.getLocalPort();
        } else {
            udp = new DatagramSocket();
            udp.connect(server);                       // only to learn our address
            localIp = udp.getLocalAddress().getHostAddress();
            localPort = udp.getLocalPort();
            udp.disconnect();                          // providers may answer from another port
            if (localIp == null || localIp.equals("0.0.0.0")) localIp = firstLanAddress();
        }
        Thread reader = new Thread(new Runnable() { public void run() { readLoop(); } }, "sip-" + name);
        reader.setDaemon(true); reader.start();
        if (!register()) {
            close();
            throw new IOException("the " + name + " login was refused");
        }
        Thread refresh = new Thread(new Runnable() { public void run() { refreshLoop(); } }, "sip-refresh-" + name);
        refresh.setDaemon(true); refresh.start();
    }

    private static String firstLanAddress() {
        try {
            Enumeration<NetworkInterface> ifs = NetworkInterface.getNetworkInterfaces();
            while (ifs.hasMoreElements()) {
                NetworkInterface n = ifs.nextElement();
                if (!n.isUp() || n.isLoopback()) continue;
                Enumeration<InetAddress> addrs = n.getInetAddresses();
                while (addrs.hasMoreElements()) {
                    InetAddress a = addrs.nextElement();
                    if (a.getAddress().length == 4) return a.getHostAddress();
                }
            }
        } catch (Exception ignored) {}
        return "127.0.0.1";
    }

    public void close() {
        closed = true; registered = false;
        Call c = current;
        if (c != null && c.media != null) c.media.close();
        current = null;
        try { if (tcp != null) tcp.close(); } catch (IOException ignored) {}
        if (udp != null) udp.close();
    }

    private synchronized void sendRaw(String text) throws IOException {
        byte[] bytes = text.getBytes(StandardCharsets.UTF_8);
        if (tcp != null) { tcp.getOutputStream().write(bytes); tcp.getOutputStream().flush(); }
        else if (udp != null) udp.send(new DatagramPacket(bytes, bytes.length, server));
    }

    private void sendQuiet(String text) {
        try { sendRaw(text); } catch (IOException ignored) {}
    }

    private void readLoop() {
        try {
            if (tcp != null) {
                InputStream in = tcp.getInputStream();
                byte[] buffer = new byte[0];
                byte[] chunk = new byte[8192];
                while (!closed) {
                    int head = indexOf(buffer, "\r\n\r\n".getBytes(StandardCharsets.UTF_8));
                    if (head < 0) {
                        int n = in.read(chunk);
                        if (n < 0) break;
                        buffer = concat(buffer, chunk, n);
                        continue;
                    }
                    String headText = new String(buffer, 0, head, StandardCharsets.UTF_8);
                    int length = 0;
                    for (String line : headText.split("\r\n"))
                        if (line.toLowerCase().startsWith("content-length:") || line.toLowerCase().startsWith("l:"))
                            length = Integer.parseInt(line.substring(line.indexOf(':') + 1).trim());
                    if (buffer.length < head + 4 + length) {
                        int n = in.read(chunk);
                        if (n < 0) break;
                        buffer = concat(buffer, chunk, n);
                        continue;
                    }
                    byte[] raw = new byte[head + 4 + length];
                    System.arraycopy(buffer, 0, raw, 0, raw.length);
                    byte[] rest = new byte[buffer.length - raw.length];
                    System.arraycopy(buffer, raw.length, rest, 0, rest.length);
                    buffer = rest;
                    if (headText.trim().length() > 0) dispatch(new SipMessage(raw));
                }
            } else {
                byte[] buf = new byte[65535];
                while (!closed) {
                    DatagramPacket p = new DatagramPacket(buf, buf.length);
                    udp.receive(p);
                    byte[] raw = new byte[p.getLength()];
                    System.arraycopy(p.getData(), 0, raw, 0, raw.length);
                    if (new String(raw, StandardCharsets.UTF_8).trim().length() > 0)
                        dispatch(new SipMessage(raw));
                }
            }
        } catch (IOException ignored) {
        }
        if (!closed) {
            registered = false;
            Call c = current;
            if (c != null) endCall(c, "Connection lost.");
            listener.registration(this, false, "connection lost");
        }
    }

    private static int indexOf(byte[] hay, byte[] needle) {
        outer:
        for (int i = 0; i + needle.length <= hay.length; i++) {
            for (int j = 0; j < needle.length; j++) if (hay[i + j] != needle[j]) continue outer;
            return i;
        }
        return -1;
    }

    private static byte[] concat(byte[] a, byte[] b, int n) {
        byte[] out = new byte[a.length + n];
        System.arraycopy(a, 0, out, 0, a.length);
        System.arraycopy(b, 0, out, a.length, n);
        return out;
    }

    private void dispatch(SipMessage msg) {
        if (msg.status() > 0) {
            LinkedBlockingQueue<SipMessage> q =
                    pending.get(key(msg.header("call-id"), msg.cseqNumber(), msg.cseqMethod()));
            if (q != null) q.offer(msg);
            return;
        }
        final SipMessage request = msg;
        Thread t = new Thread(new Runnable() { public void run() { handleRequest(request); } }, "sip-request");
        t.setDaemon(true); t.start();
    }

    private static String key(String callId, int cseq, String method) { return callId + "|" + cseq + "|" + method; }

    // ------------------------------------------------------------- messages

    private String request(String method, String uri, String toUri, String toTag, String callId,
                           int cseq, String branch, String fromTag, String body, List<String> extra) {
        StringBuilder s = new StringBuilder();
        s.append(method).append(' ').append(uri).append(" SIP/2.0\r\n");
        s.append("Via: SIP/2.0/").append(cfg.transport.toUpperCase()).append(' ').append(localIp)
         .append(':').append(localPort).append(";branch=").append(branch).append(";rport\r\n");
        s.append("Max-Forwards: 70\r\n");
        s.append("From: <sip:").append(cfg.username).append('@').append(cfg.domain)
         .append(">;tag=").append(fromTag).append("\r\n");
        s.append("To: <").append(toUri).append('>');
        if (toTag != null && toTag.length() > 0) s.append(";tag=").append(toTag);
        s.append("\r\nCall-ID: ").append(callId).append("\r\n");
        s.append("CSeq: ").append(cseq).append(' ').append(method).append("\r\n");
        s.append("Contact: <sip:").append(cfg.username).append('@').append(localIp).append(':')
         .append(localPort).append(";transport=").append(cfg.transport).append(">\r\n");
        s.append("User-Agent: HeadlessCallerPhone/1.0\r\n");
        s.append("Allow: INVITE, ACK, BYE, CANCEL, OPTIONS, REFER, NOTIFY\r\n");
        if (extra != null) for (String e : extra) s.append(e).append("\r\n");
        if (body != null && body.length() > 0) s.append("Content-Type: application/sdp\r\n");
        s.append("Content-Length: ").append(body == null ? 0 : body.getBytes(StandardCharsets.UTF_8).length);
        s.append("\r\n\r\n");
        if (body != null) s.append(body);
        return s.toString();
    }

    private String response(SipMessage msg, int code, String reason, String ourTag,
                            String body, List<String> extra) {
        String to = msg.header("to");
        if (ourTag != null && !to.contains(";tag=")) to += ";tag=" + ourTag;
        StringBuilder s = new StringBuilder();
        s.append("SIP/2.0 ").append(code).append(' ').append(reason).append("\r\n");
        for (String v : msg.all("via")) s.append("Via: ").append(v).append("\r\n");
        for (String v : msg.all("record-route")) s.append("Record-Route: ").append(v).append("\r\n");
        s.append("From: ").append(msg.header("from")).append("\r\n");
        s.append("To: ").append(to).append("\r\n");
        s.append("Call-ID: ").append(msg.header("call-id")).append("\r\n");
        s.append("CSeq: ").append(msg.header("cseq")).append("\r\n");
        if (extra != null) for (String e : extra) s.append(e).append("\r\n");
        if (body != null && body.length() > 0) s.append("Content-Type: application/sdp\r\n");
        s.append("Content-Length: ").append(body == null ? 0 : body.getBytes(StandardCharsets.UTF_8).length);
        s.append("\r\n\r\n");
        if (body != null) s.append(body);
        return s.toString();
    }

    private String contactHeader() {
        return "Contact: <sip:" + cfg.username + "@" + localIp + ":" + localPort
                + ";transport=" + cfg.transport + ">";
    }

    private interface Provisional { void on(SipMessage msg); }

    /** Send and wait for the final response. UDP retransmits until anything
     *  answers (RFC 3261 timers, simplified); TCP needs none. */
    private SipMessage transact(String raw, String callId, int cseq, String method,
                                long timeoutMs, Provisional provisional) {
        LinkedBlockingQueue<SipMessage> q = new LinkedBlockingQueue<SipMessage>();
        pending.put(key(callId, cseq, method), q);
        try {
            sendQuiet(raw);
            long deadline = System.currentTimeMillis() + timeoutMs;
            long resendAt = System.currentTimeMillis() + 1000;
            long interval = 1000;
            boolean heard = false;
            while (System.currentTimeMillis() < deadline && !closed) {
                SipMessage msg = q.poll(200, TimeUnit.MILLISECONDS);
                if (msg == null) {
                    if (!cfg.tcp() && !heard && System.currentTimeMillis() >= resendAt) {
                        sendQuiet(raw);
                        interval = Math.min(interval * 2, 4000);
                        resendAt = System.currentTimeMillis() + interval;
                    }
                    continue;
                }
                heard = true;
                if (msg.status() < 200) {
                    if (provisional != null) provisional.on(msg);
                    continue;
                }
                return msg;
            }
            return null;
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
            return null;
        } finally {
            pending.remove(key(callId, cseq, method));
        }
    }

    private String authHeader(SipMessage msg, String method, String uri) {
        if (msg.status() == 401 && msg.header("www-authenticate").length() > 0)
            return "Authorization: " + Digest.authorization(cfg, msg.header("www-authenticate"), method, uri);
        if (msg.status() == 407 && msg.header("proxy-authenticate").length() > 0)
            return "Proxy-Authorization: " + Digest.authorization(cfg, msg.header("proxy-authenticate"), method, uri);
        return null;
    }

    private static List<String> list(String... items) {
        List<String> l = new ArrayList<String>();
        for (String i : items) if (i != null) l.add(i);
        return l;
    }

    // ------------------------------------------------------------- register

    private boolean register() {
        String uri = "sip:" + cfg.domain;
        String me = "sip:" + cfg.username + "@" + cfg.domain;
        String auth = null;
        for (int attempt = 0; attempt < 2; attempt++) {
            int cseq = ++registerCseq;
            String raw = request("REGISTER", uri, me, "", registerCallId, cseq,
                    "z9hG4bK" + Digest.hex(8), registerTag, "",
                    list("Expires: " + EXPIRES, auth));
            SipMessage msg = transact(raw, registerCallId, cseq, "REGISTER", 10000, null);
            if (msg == null) return false;
            if (msg.status() >= 200 && msg.status() < 300) {
                registered = true;
                listener.registration(this, true, "online");
                return true;
            }
            auth = authHeader(msg, "REGISTER", uri);
            if (auth == null) return false;
        }
        return false;
    }

    private void refreshLoop() {
        long lastRegister = System.currentTimeMillis();
        while (!closed) {
            try { Thread.sleep(20000); } catch (InterruptedException e) { return; }
            if (!cfg.tcp()) sendQuiet("\r\n\r\n");   // NAT keepalive (RFC 5626 ping)
            if (System.currentTimeMillis() - lastRegister > (EXPIRES - 60) * 1000L) {
                if (register()) lastRegister = System.currentTimeMillis();
                else {
                    registered = false;
                    listener.registration(this, false, "registration expired");
                    return;                          // the service reconnects us
                }
            }
        }
    }

    // --------------------------------------------------------- outgoing call

    public Call dial(String target) {
        if (current != null) throw new IllegalStateException("Already on a call.");
        final String cleaned = Destinations.check(target);
        final Call call = new Call(cleaned, false);
        call.state = State.DIALING;
        call.callId = UUID.randomUUID() + "@headless-caller-phone";
        call.ourTag = Digest.hex(4);
        call.uri = "sip:" + cleaned + "@" + cfg.domain;
        call.dialogTarget = call.uri;
        current = call;
        Thread t = new Thread(new Runnable() { public void run() { dialLoop(call); } }, "sip-dial");
        t.setDaemon(true); t.start();
        return call;
    }

    private void dialLoop(final Call call) {
        try {
            call.media = new MediaSession(cfg, localIp, audioFactory.create());
            String sdp = call.media.sdp(localIp);
            String auth = null;
            SipMessage msg = null;
            for (int attempt = 0; attempt < 2; attempt++) {
                call.inviteCseq = ++call.localCseq;
                call.inviteBranch = "z9hG4bK" + Digest.hex(8);
                String raw = request("INVITE", call.uri, call.uri, "", call.callId, call.inviteCseq,
                        call.inviteBranch, call.ourTag, sdp, list(auth));
                msg = transact(raw, call.callId, call.inviteCseq, "INVITE", 70000, new Provisional() {
                    public void on(SipMessage p) {
                        if ((p.status() == 180 || p.status() == 183) && call.state == State.DIALING) {
                            call.state = State.RINGING;
                            listener.callChanged(SipEngine.this, call);
                        }
                    }
                });
                if (msg == null) { endCall(call, "No answer."); return; }
                String nextAuth = authHeader(msg, "INVITE", call.uri);
                if (nextAuth == null) break;
                // ACK the challenge (same branch/CSeq), then INVITE again with auth
                sendQuiet(request("ACK", call.uri, call.uri, SipMessage.tagOf(msg.header("to")),
                        call.callId, call.inviteCseq, call.inviteBranch, call.ourTag, "", null));
                auth = nextAuth;
                msg = null;
            }
            if (msg == null) { endCall(call, "The login was refused."); return; }
            if (msg.status() >= 300) {
                sendQuiet(request("ACK", call.uri, call.uri, SipMessage.tagOf(msg.header("to")),
                        call.callId, call.inviteCseq, call.inviteBranch, call.ourTag, "", null));
                endCall(call, plainReason(msg.status()));
                return;
            }
            String contact = SipMessage.uriOf(msg.header("contact"));
            call.dialogTarget = contact.length() > 0 ? contact : call.uri;
            call.remoteTag = SipMessage.tagOf(msg.header("to"));
            call.routes = new ArrayList<String>(msg.all("record-route"));
            Collections.reverse(call.routes);
            List<String> routes = new ArrayList<String>();
            for (String r : call.routes) routes.add("Route: " + r);
            sendQuiet(request("ACK", call.dialogTarget, call.uri, call.remoteTag, call.callId,
                    call.inviteCseq, "z9hG4bK" + Digest.hex(8), call.ourTag, "", routes));
            if (call.ended) { dialogRequest(call, "BYE", null, 5000); return; }  // hung up while ringing
            call.media.start(Sdp.parse(msg.body), 15000);
            call.state = State.CONNECTED;
            call.connectedAt = System.currentTimeMillis();
            listener.callChanged(this, call);
        } catch (IOException e) {
            endCall(call, "Audio didn't connect.");
        }
    }

    public static String plainReason(int status) {
        switch (status) {
            case 403: return "That call isn't allowed here.";
            case 404: return "That number or extension doesn't exist here.";
            case 408: case 480: return "They're not online right now.";
            case 486: case 600: return "Busy.";
            case 487: return "Call cancelled.";
            case 488: return "The other side couldn't do this audio.";
            case 603: return "They declined.";
            case 401: case 407: return "The login was refused.";
            default: return "The call didn't go through (" + status + ").";
        }
    }

    // --------------------------------------------------------- incoming call

    private void handleRequest(SipMessage msg) {
        String method = msg.method();
        Call call = current;
        if (method.equals("OPTIONS") || method.equals("NOTIFY")) {
            sendQuiet(response(msg, 200, "OK", Digest.hex(4), "", list(contactHeader())));
            return;
        }
        if (method.equals("ACK")) return;
        if (method.equals("INVITE")) {
            if (call != null && call.callId.equals(msg.header("call-id"))) {
                if (call.state == State.CONNECTED && call.media != null)   // re-INVITE / session refresh
                    sendQuiet(response(msg, 200, "OK", call.ourTag, call.media.sdp(localIp), list(contactHeader())));
                else if (call.incoming)
                    sendQuiet(response(msg, 180, "Ringing", call.ourTag, "", list(contactHeader())));
                return;
            }
            if (call != null) {
                sendQuiet(response(msg, 486, "Busy Here", Digest.hex(4), "", null));
                return;
            }
            final Call incoming = new Call(SipMessage.userOf(msg.header("from")), true);
            incoming.state = State.INCOMING;
            incoming.callId = msg.header("call-id");
            incoming.ourTag = Digest.hex(4);
            incoming.remoteTag = SipMessage.tagOf(msg.header("from"));
            incoming.uri = SipMessage.uriOf(msg.header("from"));
            String contact = SipMessage.uriOf(msg.header("contact"));
            incoming.dialogTarget = contact.length() > 0 ? contact : incoming.uri;
            incoming.routes = new ArrayList<String>(msg.all("record-route"));
            incoming.invite = msg;
            current = incoming;
            sendQuiet(response(msg, 180, "Ringing", incoming.ourTag, "", list(contactHeader())));
            listener.incoming(this, incoming);
            Thread timeout = new Thread(new Runnable() {
                public void run() {
                    try { Thread.sleep(60000); } catch (InterruptedException e) { return; }
                    if (incoming.state == State.INCOMING) {
                        sendQuiet(response(incoming.invite, 480, "Temporarily Unavailable",
                                incoming.ourTag, "", null));
                        endCall(incoming, "Missed call.");
                    }
                }
            }, "sip-ring-timeout");
            timeout.setDaemon(true); timeout.start();
            return;
        }
        if (method.equals("BYE")) {
            sendQuiet(response(msg, 200, "OK", call == null ? Digest.hex(4) : call.ourTag, "", null));
            if (call != null) endCall(call, "The other side hung up.");
            return;
        }
        if (method.equals("CANCEL")) {
            sendQuiet(response(msg, 200, "OK", call == null ? Digest.hex(4) : call.ourTag, "", null));
            if (call != null && call.incoming && call.state == State.INCOMING) {
                sendQuiet(response(call.invite, 487, "Request Terminated", call.ourTag, "", null));
                endCall(call, "The caller hung up.");
            }
            return;
        }
        sendQuiet(response(msg, 405, "Method Not Allowed", Digest.hex(4), "", null));
    }

    public void answer() {
        final Call call = current;
        if (call == null || call.state != State.INCOMING) return;
        Thread t = new Thread(new Runnable() {
            public void run() {
                try {
                    call.media = new MediaSession(cfg, localIp, audioFactory.create());
                    sendQuiet(response(call.invite, 200, "OK", call.ourTag,
                            call.media.sdp(localIp), list(contactHeader())));
                    call.state = State.CONNECTED;
                    call.connectedAt = System.currentTimeMillis();
                    listener.callChanged(SipEngine.this, call);
                    call.media.start(Sdp.parse(call.invite.body), 15000);
                    listener.callChanged(SipEngine.this, call);
                } catch (IOException e) {
                    endCall(call, "Audio didn't connect.");
                }
            }
        }, "sip-answer");
        t.setDaemon(true); t.start();
    }

    public void decline() {
        Call call = current;
        if (call == null || call.state != State.INCOMING) return;
        sendQuiet(response(call.invite, 603, "Decline", call.ourTag, "", null));
        endCall(call, "Declined.");
    }

    // ------------------------------------------------------------ in dialog

    private SipMessage dialogRequest(Call call, String method, List<String> extra, long timeoutMs) {
        String auth = null;
        for (int attempt = 0; attempt < 2; attempt++) {
            int cseq = ++call.localCseq;
            List<String> all = new ArrayList<String>();
            for (String r : call.routes) all.add("Route: " + r);
            if (extra != null) all.addAll(extra);
            if (auth != null) all.add(auth);
            String raw = request(method, call.dialogTarget, call.uri, call.remoteTag, call.callId,
                    cseq, "z9hG4bK" + Digest.hex(8), call.ourTag, "", all);
            SipMessage msg = transact(raw, call.callId, cseq, method, timeoutMs, null);
            if (msg == null) return null;
            auth = authHeader(msg, method, call.dialogTarget);
            if (auth == null) return msg;
        }
        return null;
    }

    public void hangup() {
        final Call call = current;
        if (call == null) return;
        if (call.state == State.INCOMING) { decline(); return; }
        if (!call.incoming && call.state != State.CONNECTED && call.inviteBranch != null) {
            sendQuiet(request("CANCEL", call.uri, call.uri, call.remoteTag, call.callId,
                    call.inviteCseq, call.inviteBranch, call.ourTag, "", null));
            endCall(call, "Call cancelled.");
            return;
        }
        Thread t = new Thread(new Runnable() {
            public void run() { dialogRequest(call, "BYE", null, 5000); }
        }, "sip-bye");
        t.setDaemon(true); t.start();
        endCall(call, "You hung up.");
    }

    public boolean dtmf(char digit) {
        Call call = current;
        return call != null && call.media != null && call.media.queueDtmf(digit);
    }

    /** Real SIP REFER. Returns null only if the other side accepted it;
     *  otherwise a plain reason and the call stays up. Our PC server does
     *  not do REFER yet (405) — the app tries the PC control endpoint first
     *  and says so honestly when neither works. */
    public String refer(String target) {
        Call call = current;
        if (call == null || call.state != State.CONNECTED) return "No connected call to hand over.";
        String to = "sip:" + Destinations.check(target) + "@" + cfg.domain;
        SipMessage msg = dialogRequest(call, "REFER",
                list("Refer-To: <" + to + ">",
                     "Referred-By: <sip:" + cfg.username + "@" + cfg.domain + ">"), 10000);
        if (msg == null) return "No answer to the hand-off request.";
        if (msg.status() >= 200 && msg.status() < 300) return null;
        return "The hand-off was refused (" + msg.status() + ").";
    }

    /** End locally after a hand-off the PC confirmed. */
    public void endAfterHandoff() {
        Call call = current;
        if (call != null) endCall(call, "Handed to the program.");
    }

    private void endCall(Call call, String reason) {
        synchronized (call) {
            if (call.ended) return;
            call.ended = true;
        }
        call.state = State.ENDED;
        call.endReason = reason;
        if (call.media != null) call.media.close();
        if (current == call) current = null;
        listener.callEnded(this, call);
    }
}
