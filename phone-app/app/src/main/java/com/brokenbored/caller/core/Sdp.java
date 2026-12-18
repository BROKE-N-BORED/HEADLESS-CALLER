package com.brokenbored.caller.core;

import java.security.SecureRandom;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** The one audio shape this system speaks: PCMU (0) + telephone-event (101),
 *  20 ms. RTP/TCP passive for the PC server (its relay connects to us),
 *  RTP/AVP for ordinary providers. */
public final class Sdp {
    private Sdp() {}

    public static final class Media {
        public final String ip; public final int port; public final String proto;
        public final boolean pcmu; public final boolean dtmf;
        Media(String ip, int port, String proto, boolean pcmu, boolean dtmf) {
            this.ip = ip; this.port = port; this.proto = proto; this.pcmu = pcmu; this.dtmf = dtmf;
        }
    }

    public static String offer(String localIp, int port, boolean mediaTcp) {
        StringBuilder s = new StringBuilder();
        s.append("v=0\r\n");
        s.append("o=- ").append(Math.abs(new SecureRandom().nextInt(1000000000))).append(" 1 IN IP4 ").append(localIp).append("\r\n");
        s.append("s=headless-caller-phone\r\n");
        s.append("c=IN IP4 ").append(localIp).append("\r\n");
        s.append("t=0 0\r\n");
        s.append("m=audio ").append(port).append(mediaTcp ? " TCP/RTP/AVP" : " RTP/AVP").append(" 0 101\r\n");
        s.append("a=rtpmap:0 PCMU/8000\r\n");
        s.append("a=rtpmap:101 telephone-event/8000\r\n");
        s.append("a=fmtp:101 0-16\r\n");
        s.append("a=ptime:20\r\n");
        s.append("a=sendrecv\r\n");
        if (mediaTcp) s.append("a=setup:passive\r\na=connection:new\r\n");
        return s.toString();
    }

    public static Media parse(String body) {
        if (body == null) return null;
        Matcher c = Pattern.compile("(?m)^c=IN IP4 (\\S+)").matcher(body);
        Matcher m = Pattern.compile("(?m)^m=audio (\\d+) (\\S+) ([0-9 ]+)").matcher(body);
        if (!c.find() || !m.find()) return null;
        boolean pcmu = false, dtmf = false;
        for (String p : m.group(3).trim().split("\\s+")) {
            if (p.equals("0")) pcmu = true;
            if (p.equals("101")) dtmf = true;
        }
        return new Media(c.group(1), Integer.parseInt(m.group(1)), m.group(2), pcmu, dtmf);
    }
}
