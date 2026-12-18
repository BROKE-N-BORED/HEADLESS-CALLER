package com.brokenbored.caller.core;

import java.util.LinkedHashMap;
import java.util.Map;

/** One SIP login: the home program extension, or the outside line.
 *  Field names match caller/sip_provider.py so a line config can be handed
 *  to the PC program unchanged. Passwords live only in encrypted storage
 *  on the phone (and, when the user syncs a line, on their own PC). */
public final class SipAccount {
    public final String host;
    public final int port;
    public final String domain;
    public final String username;
    public final String password;
    public final String transport;       // "tcp" or "udp"
    public final String mediaTransport;  // "rtp-tcp" or "rtp-udp"
    public final String authUsername;    // may be null

    public SipAccount(String host, int port, String domain, String username, String password,
                      String transport, String mediaTransport, String authUsername) {
        this.host = host; this.port = port; this.domain = domain;
        this.username = username; this.password = password;
        this.transport = transport; this.mediaTransport = mediaTransport;
        this.authUsername = authUsername;
    }

    public String authUser() { return authUsername != null && authUsername.length() > 0 ? authUsername : username; }
    public boolean tcp() { return "tcp".equals(transport); }
    public boolean mediaTcp() { return "rtp-tcp".equals(mediaTransport); }

    public Map<String, Object> toMap() {
        Map<String, Object> m = new LinkedHashMap<String, Object>();
        m.put("host", host); m.put("port", port); m.put("domain", domain);
        m.put("username", username); m.put("password", password);
        m.put("transport", transport); m.put("media_transport", mediaTransport);
        if (authUsername != null) m.put("auth_username", authUsername);
        return m;
    }

    public static SipAccount fromMap(Map<String, Object> m) {
        if (m == null || MiniJson.str(m, "host") == null) return null;
        Integer port = MiniJson.integer(m, "port");
        String transport = MiniJson.str(m, "transport");
        String media = MiniJson.str(m, "media_transport");
        return new SipAccount(MiniJson.str(m, "host"), port == null ? 5060 : port,
                MiniJson.str(m, "domain"), MiniJson.str(m, "username"),
                MiniJson.str(m, "password"),
                transport == null ? "udp" : transport,
                media == null ? "rtp-udp" : media,
                MiniJson.str(m, "auth_username"));
    }

    /** Never include the password in any string form. */
    @Override public String toString() {
        return "SipAccount{" + username + "@" + domain + " via " + transport + "/" + mediaTransport + "}";
    }
}
