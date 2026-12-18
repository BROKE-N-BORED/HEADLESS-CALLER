package com.brokenbored.caller.core;

import java.io.IOException;
import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.InetAddress;
import java.net.SocketTimeoutException;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashMap;
import java.util.Map;

/** Everything that talks to the PC program's pairing/control server, in one
 *  file so it can be reconciled in one place if the PC side lands slightly
 *  differently. Contract coded to:
 *
 *  PC shows a 6-digit code plus JSON {"type":"headless-caller-pair",
 *  "host":...,"sip_port":...,"pair_port":...,"domain":...,"code":"123456"}
 *  POST http://host:pair_port/pair {"code":"123456","device_name":"..."}
 *       -> {"extension":"phone","password":"...","domain":...,
 *           "sip_port":...,"program_extension":"program"}
 *  GET  http://host:pair_port/status -> {"program_online":bool,"number":...}
 *  POST http://host:pair_port/line   (line config, only when paired)
 *  POST http://host:pair_port/handoff (queue a program callback; a live call is not moved)
 *  UDP broadcast "HEADLESS-CALLER-DISCOVER" to port 5062 -> JSON reply
 *
 *  Field names are parsed tolerantly (sip_port/sipPort/port and friends).
 *  Local WiFi only; passwords never log. */
public final class PairingClient {
    private PairingClient() {}
    public static final int DISCOVER_PORT = 5062;
    public static final String DISCOVER_TEXT = "HEADLESS-CALLER-DISCOVER";

    public static final class Pc {
        public String host, domain, code;
        public Integer sipPort, pairPort;
    }

    public static final class Paired {
        public String host, domain, extension, password, programExtension, pairToken;
        public int sipPort, pairPort;

        public SipAccount account() {
            return new SipAccount(host, sipPort, domain, extension, password,
                    "tcp", "rtp-tcp", null);   // our PC server: SIP/TCP + RTP/TCP relay
        }

        public Map<String, Object> toMap() {
            Map<String, Object> m = new LinkedHashMap<String, Object>();
            m.put("host", host); m.put("domain", domain); m.put("extension", extension);
            m.put("password", password); m.put("program_extension", programExtension);
            m.put("sip_port", sipPort); m.put("pair_port", pairPort);
            if (pairToken != null) m.put("pair_token", pairToken);
            return m;
        }

        public static Paired fromMap(Map<String, Object> m) {
            if (m == null || MiniJson.str(m, "host") == null) return null;
            Paired p = new Paired();
            p.host = MiniJson.str(m, "host");
            p.domain = MiniJson.str(m, "domain");
            p.extension = MiniJson.str(m, "extension", "username");
            p.password = MiniJson.str(m, "password");
            p.programExtension = MiniJson.str(m, "program_extension", "program");
            p.pairToken = MiniJson.str(m, "pair_token", "pairToken");
            Integer sip = MiniJson.integer(m, "sip_port", "sipPort");
            Integer pair = MiniJson.integer(m, "pair_port", "pairPort");
            p.sipPort = sip == null ? 5060 : sip;
            p.pairPort = pair == null ? 5063 : pair;
            return p;
        }
    }

    public static Pc parsePayload(String text) {
        Map<String, Object> m = MiniJson.asMap(MiniJson.parse(text.trim()));
        Pc pc = new Pc();
        pc.host = MiniJson.str(m, "host", "ip", "address");
        pc.domain = MiniJson.str(m, "domain", "realm");
        pc.code = MiniJson.str(m, "code", "pairing_code", "pin");
        pc.sipPort = MiniJson.integer(m, "sip_port", "sipPort", "port");
        pc.pairPort = MiniJson.integer(m, "pair_port", "pairPort", "pairing_port", "control_port");
        if (pc.host == null) throw new IllegalArgumentException("that pairing text has no PC address");
        return pc;
    }

    /** Find the PC on this WiFi. Returns null if nothing answers. */
    public static Pc discover() {
        DatagramSocket socket = null;
        try {
            socket = new DatagramSocket();
            socket.setBroadcast(true);
            socket.setSoTimeout(3000);
            byte[] data = DISCOVER_TEXT.getBytes(StandardCharsets.UTF_8);
            socket.send(new DatagramPacket(data, data.length,
                    InetAddress.getByName("255.255.255.255"), DISCOVER_PORT));
            byte[] buf = new byte[4096];
            DatagramPacket reply = new DatagramPacket(buf, buf.length);
            socket.receive(reply);
            String text = new String(reply.getData(), 0, reply.getLength(), StandardCharsets.UTF_8);
            Pc pc;
            try { pc = parsePayload(text); }
            catch (Exception e) {
                pc = new Pc();   // a reply with no host still tells us who sent it
                try {
                    Map<String, Object> m = MiniJson.asMap(MiniJson.parse(text));
                    pc.domain = MiniJson.str(m, "domain");
                    pc.sipPort = MiniJson.integer(m, "sip_port", "sipPort", "port");
                    pc.pairPort = MiniJson.integer(m, "pair_port", "pairPort", "control_port");
                } catch (Exception ignored) {}
            }
            if (pc.host == null) pc.host = reply.getAddress().getHostAddress();
            return pc;
        } catch (SocketTimeoutException e) {
            return null;
        } catch (IOException e) {
            return null;
        } finally {
            if (socket != null) socket.close();
        }
    }

    private static String base(String host, int pairPort) { return "http://" + host + ":" + pairPort; }

    public static Paired pair(Pc pc, String code, String deviceName) throws IOException {
        int pairPort = pc.pairPort == null ? 5063 : pc.pairPort;
        Map<String, Object> body = new LinkedHashMap<String, Object>();
        body.put("code", code);
        body.put("device_name", deviceName);
        NetHttp.Resp r = NetHttp.request("POST", base(pc.host, pairPort) + "/pair", body, null);
        if (!r.ok()) throw new IOException("Pairing didn't work (" + r.errorLine() + "). Check the code on the PC.");
        Paired p = new Paired();
        p.host = first(MiniJson.str(r.json, "host", "ip"), pc.host);
        p.domain = first(MiniJson.str(r.json, "domain", "realm"), pc.domain);
        p.extension = MiniJson.str(r.json, "extension", "username", "user");
        p.password = MiniJson.str(r.json, "password");
        p.pairToken = MiniJson.str(r.json, "pair_token", "pairToken");
        p.programExtension = first(MiniJson.str(r.json, "program_extension", "program", "ai_extension"), "program");
        Integer sip = MiniJson.integer(r.json, "sip_port", "sipPort", "port");
        p.sipPort = sip != null ? sip : (pc.sipPort == null ? 5060 : pc.sipPort);
        Integer pair = MiniJson.integer(r.json, "pair_port", "pairPort", "control_port");
        p.pairPort = pair == null ? pairPort : pair;
        if (p.extension == null || p.password == null || p.domain == null)
            throw new IOException("The PC answered but didn't send a full phone login.");
        return p;
    }

    public static Map<String, Object> status(Paired p) throws IOException {
        NetHttp.Resp r = NetHttp.request("GET", base(p.host, p.pairPort) + "/status", null, null);
        if (!r.ok()) throw new IOException(r.errorLine());
        return r.json;
    }

    /** Hand the outside line to the user's own PC so the program can use the
     *  same number. Field names are caller/sip_provider.py's. */
    public static NetHttp.Resp postLine(Paired p, String provider, String number,
                                        SipAccount line) throws IOException {
        Map<String, Object> body = new LinkedHashMap<String, Object>();
        body.put("provider", provider);
        body.put("number", number);
        if (p.pairToken != null) body.put("pair_token", p.pairToken);
        body.putAll(line.toMap());
        return NetHttp.request("POST", base(p.host, p.pairPort) + "/line", body, null);
    }

    public static NetHttp.Resp handoff(Paired p, String peer, String line) throws IOException {
        Map<String, Object> body = new LinkedHashMap<String, Object>();
        body.put("action", "request_program_call");
        if (p.pairToken != null) body.put("pair_token", p.pairToken);
        body.put("peer", peer);
        body.put("line", line);
        body.put("to", p.programExtension);
        return NetHttp.request("POST", base(p.host, p.pairPort) + "/handoff", body, null);
    }

    private static String first(String a, String b) { return a != null ? a : b; }
}
